/**
 * Claude Code Conversation Manager - Frontend
 */

// API client
const api = {
    async get(url) {
        const response = await fetch(url);
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.json();
    },

    async post(url, data = {}) {
        const response = await fetch(url, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data),
        });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.json();
    },

    async delete(url) {
        const response = await fetch(url, { method: 'DELETE' });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.json();
    },

    // API endpoints
    getProjects: () => api.get('/api/projects'),
    getConversations: (params = {}) => {
        const query = new URLSearchParams(params).toString();
        return api.get(`/api/conversations${query ? `?${query}` : ''}`);
    },
    getConversation: (id) => api.get(`/api/conversation/${id}`),
    getConversationContent: (id) => api.get(`/api/conversation/${id}/content`),
    scan: (force = false) => api.post(`/api/scan?force=${force}`),
    generateSummary: (id, force = false) => api.post(`/api/conversation/${id}/summarise`, { force }),
    deleteConversation: (id) => api.delete(`/api/conversation/${id}`),

    // Chat API
    startChat: (projectId = null) => api.post('/api/chat/start', { project_id: projectId }),
    endChat: (sessionId) => api.post('/api/chat/end', { session_id: sessionId }),

    // Streaming chat message (returns async generator)
    async *sendChatMessage(sessionId, message) {
        const response = await fetch('/api/chat/message', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ session_id: sessionId, message }),
        });

        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }

        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';

        while (true) {
            const { done, value } = await reader.read();
            if (done) break;

            buffer += decoder.decode(value, { stream: true });
            const lines = buffer.split('\n');
            buffer = lines.pop() || '';

            for (const line of lines) {
                if (line.startsWith('data: ')) {
                    try {
                        const data = JSON.parse(line.slice(6));
                        yield data;
                    } catch (e) {
                        console.error('Failed to parse SSE data:', e);
                    }
                }
            }
        }
    },
};

// State
const state = {
    projects: [],
    currentView: 'dashboard',
    currentProjectId: null,
    currentConversationId: null,
    searchQuery: '',
};

// Chat state
const chatState = {
    sessionId: null,
    projectId: null,  // null = global scope, number = project-scoped
    messages: [],  // { role: 'user'|'assistant', content: string, sources: number[] }
    isStreaming: false,
};

// DOM helpers
const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => document.querySelectorAll(selector);

function showLoading() {
    $('#loading').classList.remove('hidden');
}

function hideLoading() {
    $('#loading').classList.add('hidden');
}

function showToast(message, type = 'info') {
    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    toast.textContent = message;
    document.body.appendChild(toast);
    setTimeout(() => toast.remove(), 3000);
}

function formatDate(dateStr) {
    if (!dateStr) return 'Unknown';
    const date = new Date(dateStr);
    return date.toLocaleDateString('en-GB', {
        day: 'numeric',
        month: 'short',
        year: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
    });
}

function formatTokens(input, output) {
    const total = (input || 0) + (output || 0);
    if (total >= 1000000) return `${(total / 1000000).toFixed(1)}M tokens`;
    if (total >= 1000) return `${(total / 1000).toFixed(1)}K tokens`;
    return `${total} tokens`;
}

function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

// Render functions
async function loadProjects() {
    try {
        const data = await api.getProjects();
        state.projects = data.projects;
        renderProjectsList();
    } catch (error) {
        console.error('Failed to load projects:', error);
        showToast('Failed to load projects', 'error');
    }
}

function renderProjectsList() {
    const container = $('#projects-list');
    if (state.projects.length === 0) {
        container.innerHTML = '<p class="empty-state">No projects found. Click Rescan.</p>';
        return;
    }

    container.innerHTML = `
        <h3>Projects</h3>
        ${state.projects.map(p => `
            <a href="#/project/${p.id}" class="project-link ${state.currentProjectId === p.id ? 'active' : ''}"
               title="${p.summary ? escapeHtml(p.summary) : 'No description'}">
                <div class="project-info">
                    <span class="project-name">${escapeHtml(p.display_name)}</span>
                    ${p.summary ? `<span class="project-summary">${escapeHtml(p.summary)}</span>` : ''}
                </div>
                <span class="project-count">${p.conversation_count}</span>
            </a>
        `).join('')}
    `;
}

async function renderDashboard() {
    const content = $('#main-content');
    showLoading();

    try {
        const data = await api.getConversations({ limit: 20 });
        hideLoading();

        if (data.conversations.length === 0) {
            // Check if we have projects with conversations - if so, there may be a sync issue
            const totalProjectConversations = state.projects.reduce((sum, p) => sum + (p.conversation_count || 0), 0);
            if (totalProjectConversations > 0) {
                console.warn('Dashboard shows no conversations but projects have', totalProjectConversations, 'total');
                // Try refreshing projects to sync state
                await loadProjects();
            }

            content.innerHTML = `
                <div class="empty-state">
                    <h3>No conversations found</h3>
                    <p>Click "Rescan" to scan for Claude Code conversations.</p>
                </div>
            `;
            return;
        }

        content.innerHTML = `
            <div class="dashboard">
                ${renderChatPanel()}
                <section class="section">
                    <h2>Recent Conversations</h2>
                    <div class="conversations-grid">
                        ${data.conversations.map(renderConversationCard).join('')}
                    </div>
                </section>
            </div>
        `;
        setupChatEventListeners();
    } catch (error) {
        hideLoading();
        console.error('Failed to load dashboard conversations:', error);
        content.innerHTML = `<div class="empty-state"><h3>Error loading conversations</h3></div>`;
    }
}

function renderConversationCard(conv) {
    return `
        <a href="#/conversation/${conv.id}" class="conversation-card">
            <div class="card-header">
                <span class="project-name">${escapeHtml(conv.project_name)}</span>
                <span class="date">${formatDate(conv.modified_at)}</span>
            </div>
            <div class="card-preview">${escapeHtml(conv.first_message_preview || 'No preview available')}</div>
            <div class="card-meta">
                <span class="message-count">${conv.message_count} messages</span>
                <span class="token-count">${formatTokens(conv.total_input_tokens, conv.total_output_tokens)}</span>
            </div>
            <div class="card-summary">${conv.summary ? escapeHtml(conv.summary) : ''}</div>
        </a>
    `;
}

async function renderProjectView(projectId) {
    const content = $('#main-content');
    showLoading();
    state.currentProjectId = projectId;

    const project = state.projects.find(p => p.id === projectId);
    const projectName = project ? project.display_name : 'Project';
    const projectSummary = project?.summary;

    try {
        const data = await api.getConversations({ project_id: projectId, limit: 100 });
        hideLoading();

        content.innerHTML = `
            <div class="project-view">
                ${renderChatPanel(projectId)}
                <div class="project-header">
                    <div class="project-header-info">
                        <h2>${escapeHtml(projectName)}</h2>
                        ${projectSummary ? `<p class="project-description">${escapeHtml(projectSummary)}</p>` : ''}
                    </div>
                    <span class="conversation-count">${data.total} conversations</span>
                </div>
                <div class="conversations-list">
                    ${data.conversations.map(renderConversationCard).join('')}
                </div>
            </div>
        `;

        setupChatEventListeners(projectId);
        renderProjectsList(); // Update active state
    } catch (error) {
        hideLoading();
        content.innerHTML = `<div class="empty-state"><h3>Error loading project</h3></div>`;
    }
}

async function renderConversationView(conversationId) {
    const content = $('#main-content');
    showLoading();
    state.currentConversationId = conversationId;

    try {
        const [meta, contentData] = await Promise.all([
            api.getConversation(conversationId),
            api.getConversationContent(conversationId),
        ]);
        hideLoading();

        content.innerHTML = `
            <div class="conversation-view">
                <div class="conversation-header">
                    <div class="conversation-meta">
                        <h2>${escapeHtml(meta.project_name)} / ${escapeHtml(meta.file_name)}</h2>
                        <div class="meta-details">
                            <span>${meta.message_count} messages</span>
                            <span>${formatTokens(meta.total_input_tokens, meta.total_output_tokens)}</span>
                            <span>${formatDate(meta.created_at)} - ${formatDate(meta.modified_at)}</span>
                            ${meta.tools_used.length > 0 ? `<span>Tools: ${meta.tools_used.join(', ')}</span>` : ''}
                        </div>
                    </div>
                    <div class="conversation-actions">
                        <button id="generate-summary-btn" class="btn btn-secondary">
                            ${meta.summary ? 'Regenerate Summary' : 'Generate Summary'}
                        </button>
                        <button id="delete-conversation-btn" class="btn btn-danger">
                            Delete
                        </button>
                    </div>
                </div>
                <div class="summary-box ${meta.summary ? '' : 'hidden'}" id="summary-box">
                    <strong>Summary:</strong>
                    <span id="summary-text">${meta.summary ? escapeHtml(meta.summary) : ''}</span>
                </div>
                <div class="messages-list">
                    ${contentData.messages.map(renderMessage).join('')}
                </div>
            </div>
        `;

        // Attach button handlers
        $('#generate-summary-btn').addEventListener('click', () => generateSummary(conversationId));
        $('#delete-conversation-btn').addEventListener('click', () => deleteConversation(conversationId));

    } catch (error) {
        hideLoading();
        content.innerHTML = `<div class="empty-state"><h3>Error loading conversation</h3></div>`;
    }
}

function renderMessage(msg) {
    const role = msg.role || 'unknown';
    const content = renderMessageContent(msg.content);
    const tools = msg.tools || [];

    return `
        <div class="message ${role}">
            <div class="message-header">
                <span class="role">${role}</span>
                <span class="timestamp">${formatDate(msg.timestamp)}</span>
            </div>
            <div class="message-content">${content}</div>
            ${tools.length > 0 ? `
                <div class="message-tools">
                    Tools used: ${tools.map(t => `<code>${escapeHtml(t)}</code>`).join(', ')}
                </div>
            ` : ''}
        </div>
    `;
}

function renderMessageContent(content) {
    if (typeof content === 'string') {
        return formatText(content);
    }

    if (!Array.isArray(content)) return '';

    return content.map(block => {
        if (block.type === 'text') {
            return formatText(block.text || '');
        }
        if (block.type === 'tool_use') {
            return renderToolUse(block);
        }
        if (block.type === 'tool_result') {
            return `<div class="tool-result"><em>Tool result</em></div>`;
        }
        if (block.type === 'thinking') {
            return ''; // Hide thinking blocks
        }
        return '';
    }).join('');
}

function renderToolUse(block) {
    const name = block.name || 'Unknown';
    const input = block.input || {};
    const inputStr = JSON.stringify(input, null, 2);

    return `
        <div class="tool-block">
            <div class="tool-header" onclick="this.nextElementSibling.classList.toggle('expanded')">
                <span class="tool-name">${escapeHtml(name)}</span>
                <span>Click to expand</span>
            </div>
            <div class="tool-content">
                <pre><code>${escapeHtml(inputStr)}</code></pre>
            </div>
        </div>
    `;
}

function formatText(text) {
    if (!text) return '';

    // Escape HTML first
    let formatted = escapeHtml(text);

    // Store code blocks to protect them from further processing
    const codeBlocks = [];
    formatted = formatted.replace(/```(\w*)\n([\s\S]*?)```/g, (match, lang, code) => {
        const placeholder = `__CODE_BLOCK_${codeBlocks.length}__`;
        codeBlocks.push(`<pre><code class="language-${lang}">${code.trim()}</code></pre>`);
        return placeholder;
    });

    // Store inline code to protect it
    const inlineCodes = [];
    formatted = formatted.replace(/`([^`]+)`/g, (match, code) => {
        const placeholder = `__INLINE_CODE_${inlineCodes.length}__`;
        inlineCodes.push(`<code>${code}</code>`);
        return placeholder;
    });

    // Convert headers (# to ######) - must be at start of line
    formatted = formatted.replace(/^(#{1,6})\s+(.+)$/gm, (match, hashes, content) => {
        const level = hashes.length;
        return `<h${level}>${content}</h${level}>`;
    });

    // Convert unordered lists (- or * at start of line)
    formatted = formatted.replace(/(?:^[-*]\s+.+$\n?)+/gm, (match) => {
        const items = match.trim().split('\n').map(line => {
            const content = line.replace(/^[-*]\s+/, '');
            return `<li>${content}</li>`;
        }).join('');
        return `<ul>${items}</ul>\n`;
    });

    // Convert ordered lists (1. 2. etc at start of line)
    formatted = formatted.replace(/(?:^\d+\.\s+.+$\n?)+/gm, (match) => {
        const items = match.trim().split('\n').map(line => {
            const content = line.replace(/^\d+\.\s+/, '');
            return `<li>${content}</li>`;
        }).join('');
        return `<ol>${items}</ol>\n`;
    });

    // Convert bold (**text** or __text__)
    formatted = formatted.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
    formatted = formatted.replace(/__(.+?)__/g, '<strong>$1</strong>');

    // Convert italic (*text* or _text_)
    // Use word boundary checks to avoid matching underscores in variable_names
    formatted = formatted.replace(/(?<![*\w])\*([^*]+)\*(?![*\w])/g, '<em>$1</em>');
    formatted = formatted.replace(/(?<![_\w])_([^_]+)_(?![_\w])/g, '<em>$1</em>');

    // Convert links [text](url) - validate URL protocol for security
    formatted = formatted.replace(/\[([^\]]+)\]\(([^)]+)\)/g, (match, linkText, url) => {
        if (/^(https?:\/\/|mailto:)/i.test(url)) {
            return `<a href="${url}" target="_blank" rel="noopener noreferrer">${linkText}</a>`;
        }
        return `${linkText} (${url})`;
    });

    // Restore inline code
    inlineCodes.forEach((code, i) => {
        formatted = formatted.replace(`__INLINE_CODE_${i}__`, code);
    });

    // Restore code blocks
    codeBlocks.forEach((block, i) => {
        formatted = formatted.replace(`__CODE_BLOCK_${i}__`, block);
    });

    // Convert newlines to <br> (but not inside block elements)
    const blockPattern = /(<pre>[\s\S]*?<\/pre>|<ul>[\s\S]*?<\/ul>|<ol>[\s\S]*?<\/ol>|<h[1-6]>[\s\S]*?<\/h[1-6]>)/;
    const parts = formatted.split(blockPattern);
    formatted = parts.map(part => {
        if (part && part.match(/^<(pre|ul|ol|h[1-6])>/)) return part;
        return part.replace(/\n/g, '<br>');
    }).join('');

    return formatted;
}

async function generateSummary(conversationId) {
    const btn = $('#generate-summary-btn');
    btn.disabled = true;
    btn.textContent = 'Generating...';

    try {
        const result = await api.generateSummary(conversationId, true);
        $('#summary-box').classList.remove('hidden');
        $('#summary-text').textContent = result.summary;
        btn.textContent = 'Regenerate Summary';
        showToast('Summary generated successfully', 'success');
    } catch (error) {
        showToast('Failed to generate summary', 'error');
        btn.textContent = 'Generate Summary';
    } finally {
        btn.disabled = false;
    }
}

async function deleteConversation(conversationId) {
    if (!confirm('Delete this conversation? It will be hidden and won\'t reappear on rescan.')) {
        return;
    }

    const btn = $('#delete-conversation-btn');
    btn.disabled = true;
    btn.textContent = 'Deleting...';

    try {
        await api.deleteConversation(conversationId);
        showToast('Conversation deleted', 'success');
        // Refresh projects list and go back to dashboard
        await loadProjects();
        window.location.hash = '#/';
    } catch (error) {
        showToast('Failed to delete conversation', 'error');
        btn.disabled = false;
        btn.textContent = 'Delete';
    }
}

async function performScan(force = false) {
    const btn = $('#scan-btn');
    btn.disabled = true;

    // Animated progress messages
    const messages = force
        ? ['Force scanning...', 'Reprocessing conversations...', 'Generating summaries...']
        : ['Scanning...', 'Finding conversations...', 'Generating project summaries...'];
    let messageIndex = 0;
    btn.textContent = messages[0];

    const progressInterval = setInterval(() => {
        messageIndex = (messageIndex + 1) % messages.length;
        btn.textContent = messages[messageIndex];
    }, 2000);

    let scanSucceeded = false;
    try {
        const result = await api.scan(force);
        let msg = force
            ? `Force scan: ${result.conversations_updated} reprocessed`
            : `Scan: ${result.conversations_new} new, ${result.conversations_updated} updated`;
        if (result.projects_summarized > 0) {
            msg += `, ${result.projects_summarized} projects summarized`;
        }
        showToast(msg, 'success');
        scanSucceeded = true;
    } catch (error) {
        showToast('Scan failed', 'error');
    } finally {
        clearInterval(progressInterval);
        btn.disabled = false;
        btn.textContent = 'Rescan';
    }

    // Refresh UI separately - don't show scan failure if UI refresh fails
    if (scanSucceeded) {
        try {
            await loadProjects();
            if (state.currentView === 'dashboard') {
                await renderDashboard();
            }
        } catch (error) {
            console.error('Failed to refresh UI after scan:', error);
        }
    }
}

async function performSearch(query) {
    state.searchQuery = query;

    if (!query) {
        if (state.currentView === 'dashboard') {
            await renderDashboard();
        }
        return;
    }

    const content = $('#main-content');
    showLoading();

    try {
        const data = await api.getConversations({ search: query, limit: 50 });
        hideLoading();

        content.innerHTML = `
            <div class="dashboard">
                <section class="section">
                    <h2>Search Results for "${escapeHtml(query)}"</h2>
                    ${data.conversations.length === 0 ? '<p>No conversations found.</p>' : `
                        <div class="conversations-grid">
                            ${data.conversations.map(renderConversationCard).join('')}
                        </div>
                    `}
                </section>
            </div>
        `;
    } catch (error) {
        hideLoading();
        showToast('Search failed', 'error');
    }
}

// Chat UI functions
function renderChatPanel(projectId = null) {
    const project = projectId ? state.projects.find(p => p.id === projectId) : null;
    const scopeLabel = project
        ? `Chat about ${project.display_name}`
        : 'Chat with your conversations';
    const scopeIndicator = project
        ? '<span class="chat-scope-indicator project-scope">Project</span>'
        : '<span class="chat-scope-indicator global-scope">All</span>';
    const placeholder = project
        ? `Ask about conversations in ${project.display_name}...`
        : 'Ask about your conversations...';

    return `
        <div class="chat-panel" id="chat-panel" data-project-id="${projectId || ''}">
            <div class="chat-header">
                <div class="chat-title">
                    <h3>${escapeHtml(scopeLabel)}</h3>
                    ${scopeIndicator}
                </div>
                <button id="chat-toggle" class="btn btn-secondary btn-sm">
                    ${chatState.sessionId ? 'End Chat' : 'Start Chat'}
                </button>
            </div>
            <div class="chat-messages" id="chat-messages">
                ${chatState.messages.map(renderChatMessage).join('')}
                ${!chatState.sessionId && chatState.messages.length === 0 ?
                    '<p class="chat-placeholder">Click "Start Chat" to begin asking questions about your conversation history.</p>' : ''}
            </div>
            <div class="chat-input-container">
                <input
                    type="text"
                    id="chat-input"
                    class="chat-input"
                    placeholder="${escapeHtml(placeholder)}"
                    ${!chatState.sessionId ? 'disabled' : ''}
                >
                <button
                    id="chat-send"
                    class="btn btn-primary"
                    ${!chatState.sessionId || chatState.isStreaming ? 'disabled' : ''}
                >
                    Send
                </button>
            </div>
        </div>
    `;
}

function renderChatMessage(msg) {
    const sourcesHtml = msg.sources?.length
        ? `<div class="chat-sources">
            Sources: ${msg.sources.map(id =>
                `<a href="#/conversation/${id}" class="source-link">#${id}</a>`
            ).join(', ')}
           </div>`
        : '';

    return `
        <div class="chat-message ${msg.role}">
            <div class="chat-message-content">${formatText(msg.content)}</div>
            ${sourcesHtml}
        </div>
    `;
}

async function startChat(projectId = null) {
    try {
        const btn = $('#chat-toggle');
        btn.disabled = true;
        btn.textContent = 'Starting...';

        const { session_id, project_id } = await api.startChat(projectId);
        chatState.sessionId = session_id;
        chatState.projectId = project_id;
        chatState.messages = [];
        updateChatUI(projectId);

        const project = projectId ? state.projects.find(p => p.id === projectId) : null;
        const scopeMsg = project ? `Chat started for ${project.display_name}` : 'Chat session started';
        showToast(scopeMsg, 'success');
    } catch (error) {
        console.error('Failed to start chat:', error);
        showToast('Failed to start chat session', 'error');
        updateChatUI(projectId);
    }
}

async function endChat() {
    if (chatState.sessionId) {
        try {
            await api.endChat(chatState.sessionId);
        } catch (error) {
            console.error('Error ending chat:', error);
        }
        const previousProjectId = chatState.projectId;
        chatState.sessionId = null;
        chatState.projectId = null;
        chatState.messages = [];
        updateChatUI(previousProjectId);
        showToast('Chat session ended', 'info');
    }
}

async function sendChatMessage() {
    const input = $('#chat-input');
    const message = input.value.trim();
    if (!message || !chatState.sessionId || chatState.isStreaming) return;

    input.value = '';
    chatState.isStreaming = true;

    // Add user message
    chatState.messages.push({ role: 'user', content: message, sources: [] });
    updateChatUI();

    // Scroll to bottom
    const messagesContainer = $('#chat-messages');
    messagesContainer.scrollTop = messagesContainer.scrollHeight;

    // Stream assistant response
    let assistantContent = '';
    const sources = [];

    // Create streaming message element
    const streamingDiv = document.createElement('div');
    streamingDiv.className = 'chat-message assistant streaming';
    streamingDiv.innerHTML = '<div class="chat-message-content">...</div>';
    messagesContainer.appendChild(streamingDiv);

    try {
        for await (const chunk of api.sendChatMessage(chatState.sessionId, message)) {
            if (chunk.type === 'text') {
                assistantContent += chunk.content || '';
                streamingDiv.innerHTML = `
                    <div class="chat-message-content">${formatText(assistantContent)}</div>
                    ${sources.length ? `<div class="chat-sources">Sources: ${sources.map(id =>
                        `<a href="#/conversation/${id}" class="source-link">#${id}</a>`
                    ).join(', ')}</div>` : ''}
                `;
                messagesContainer.scrollTop = messagesContainer.scrollHeight;
            } else if (chunk.type === 'source') {
                if (!sources.includes(chunk.conversation_id)) {
                    sources.push(chunk.conversation_id);
                }
            } else if (chunk.type === 'error') {
                showToast(chunk.content, 'error');
            }
        }

        // Finalize message
        streamingDiv.remove();
        chatState.messages.push({
            role: 'assistant',
            content: assistantContent,
            sources
        });
    } catch (error) {
        console.error('Error sending chat message:', error);
        showToast('Error sending message', 'error');
        streamingDiv.remove();
    } finally {
        chatState.isStreaming = false;
        updateChatUI();
    }
}

function updateChatUI(projectId = null) {
    const panel = $('#chat-panel');
    if (panel) {
        // Use the data attribute if projectId not explicitly passed
        const currentProjectId = projectId ?? (panel.dataset.projectId ? parseInt(panel.dataset.projectId) : null);
        panel.outerHTML = renderChatPanel(currentProjectId);
        setupChatEventListeners(currentProjectId);
    }
}

function setupChatEventListeners(projectId = null) {
    const toggleBtn = $('#chat-toggle');
    if (toggleBtn) {
        toggleBtn.addEventListener('click', () => {
            if (chatState.sessionId) {
                endChat();
            } else {
                startChat(projectId);
            }
        });
    }

    const sendBtn = $('#chat-send');
    if (sendBtn) {
        sendBtn.addEventListener('click', sendChatMessage);
    }

    const input = $('#chat-input');
    if (input) {
        input.addEventListener('keypress', (e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                sendChatMessage();
            }
        });
    }
}

// Router
function handleRoute() {
    const hash = window.location.hash || '#/';
    const [, path, id] = hash.match(/#\/(\w+)?(?:\/(\d+))?/) || [];

    // Determine new scope
    const newProjectId = (path === 'project' && id) ? parseInt(id) : null;

    // End chat session if scope is changing
    if (chatState.sessionId && chatState.projectId !== newProjectId) {
        endChat();
    }

    // Update nav
    $$('.nav-link').forEach(link => link.classList.remove('active'));

    if (!path || path === '') {
        state.currentView = 'dashboard';
        state.currentProjectId = null;
        state.currentConversationId = null;
        $('[data-view="dashboard"]')?.classList.add('active');
        renderDashboard();
    } else if (path === 'project' && id) {
        state.currentView = 'project';
        renderProjectView(parseInt(id));
    } else if (path === 'conversation' && id) {
        state.currentView = 'conversation';
        renderConversationView(parseInt(id));
    }
}

// Event listeners
function setupEventListeners() {
    // Scan button (Shift+click for force rescan)
    $('#scan-btn').addEventListener('click', (e) => performScan(e.shiftKey));

    // Search input
    let searchTimeout;
    $('#search-input').addEventListener('input', (e) => {
        clearTimeout(searchTimeout);
        searchTimeout = setTimeout(() => performSearch(e.target.value), 300);
    });

    // Hash change (routing)
    window.addEventListener('hashchange', handleRoute);
}

// Initialize
async function init() {
    setupEventListeners();
    await loadProjects();
    handleRoute();
}

document.addEventListener('DOMContentLoaded', init);
