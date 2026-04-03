/**
 * 三国狼人杀 - 前端应用
 */

// Socket.io 连接
const socket = io();

// 游戏状态
let gameState = {
    characters: {},  // 改为对象格式存储完整配置
    selectedCharacters: [],
    settings: {
        discussionRounds: 3,
        godMode: true,
        spectatorMode: false
    },
    players: [],
    messages: [],
    logs: [],
    currentPhase: 'night',
    currentDay: 1,
    viewMode: 'god', // 'god' 或 'spectator'
    editingCharacter: null,
    gameOver: false  // 游戏是否结束
};

// ===== 初始化 =====
document.addEventListener('DOMContentLoaded', () => {
    initStars();
    loadSettings();
    setupSocketListeners();
});

// 初始化星空背景
function initStars() {
    const starsContainer = document.querySelector('.stars');
    if (!starsContainer) return;
    
    for (let i = 0; i < 50; i++) {
        const star = document.createElement('div');
        star.className = 'star';
        star.style.left = `${Math.random() * 100}%`;
        star.style.top = `${Math.random() * 100}%`;
        star.style.animationDelay = `${Math.random() * 2}s`;
        starsContainer.appendChild(star);
    }
}

// ===== Socket.io 事件监听 =====
function setupSocketListeners() {
    socket.on('connect', () => {
        console.log('Connected to server');
    });

    socket.on('game_start', (data) => {
        gameState.players = data.players;
        gameState.gameOver = false;
        showGameInterface();
        addSystemMessage('游戏开始！所有玩家已就位。');
        
        // 根据设置自动选择视图模式
        const isSpectator = gameState.settings.spectatorMode;
        setViewMode(isSpectator ? 'spectator' : 'god');
        
        updatePlayerList();
    });

    socket.on('phase_change', (data) => {
        gameState.currentPhase = data.phase;
        gameState.currentDay = data.day;
        showPhaseTransition(data.phase, data.day);
        updatePhaseBadge();
        
        // 添加阶段切换的系统消息（使用阶段样式）
        const phaseNames = {
            'night': '🌙 夜幕降临',
            'day': '☀️ 天亮了',
            'wolf': '🐺 狼人行动阶段',
            'seer': '👁️ 预言家行动阶段',
            'witch': '🧪 女巫行动阶段',
            'vote': '⚖️ 投票阶段',
            'death': '💀 有人倒下了'
        };
        if (phaseNames[data.phase]) {
            addPhaseMessage(data.phase, phaseNames[data.phase]);
        }
    });

    socket.on('player_message', (data) => {
        addPlayerMessage(data.character, data.message, data.is_night);
    });

    socket.on('system_message', (data) => {
        let message = data.message;
        
        // 旁观模式下处理敏感信息
        if (gameState.viewMode === 'spectator' && !gameState.gameOver) {
            if (containsSensitiveInfo(message)) {
                message = obfuscateMessage(message);
            }
        }
        
        // 根据消息类型选择样式
        const msgType = data.type || 'info';
        if (msgType === 'death') {
            addSystemMessage(message, 'death');
        } else if (msgType === 'phase') {
            addSystemMessage(message, 'phase');
        } else {
            addSystemMessage(message, 'info');
        }
        addLog(data.message, data.type);
    });

    socket.on('player_death', (data) => {
        handlePlayerDeath(data.character, data.reason);
    });

    socket.on('vote_result', (data) => {
        handleVoteResult(data.votes, data.eliminated);
    });

    socket.on('game_end', (data) => {
        showGameOver(data.winner);
    });

    socket.on('error', (data) => {
        alert('错误: ' + data.message);
    });
}

// ===== 页面导航 =====
function showMainMenu() {
    hideAllPages();
    document.getElementById('main-menu').classList.remove('hidden');
}

function showCharacterConfig() {
    hideAllPages();
    document.getElementById('character-config').classList.remove('hidden');
    renderCharacterGrid();
}

function showSettings() {
    hideAllPages();
    document.getElementById('settings-page').classList.remove('hidden');
}

function showGameInterface() {
    hideAllPages();
    document.getElementById('game-interface').classList.remove('hidden');
    updatePlayerList();
}

function hideAllPages() {
    document.getElementById('main-menu').classList.add('hidden');
    document.getElementById('character-config').classList.add('hidden');
    document.getElementById('settings-page').classList.add('hidden');
    document.getElementById('game-interface').classList.add('hidden');
}

// ===== 角色配置 =====
async function loadSettings() {
    try {
        const response = await fetch('/api/settings');
        const data = await response.json();
        
        // 更新角色配置
        if (data.characters) {
            gameState.characters = data.characters;
        }
        
        // 更新设置
        if (data.settings) {
            const settings = data.settings;
            document.getElementById('discussion-rounds').value = settings.discussion_rounds || 3;
            
            // 视图模式滑块：false=上帝模式(unchecked), true=旁观模式(checked)
            const isSpectator = settings.spectator_mode === true;
            document.getElementById('view-mode-toggle').checked = isSpectator;
            updateViewModeUI(isSpectator);
            
            // 加载角色提示词（优先使用已保存的，否则使用默认）
            const rolePrompts = settings.role_prompts || {};
            const defaultRolePrompts = data.default_role_prompts || {};
            
            document.getElementById('wolf-prompt').value = rolePrompts['狼人'] || defaultRolePrompts['狼人'] || '';
            document.getElementById('villager-prompt').value = rolePrompts['平民'] || defaultRolePrompts['平民'] || '';
            document.getElementById('seer-prompt').value = rolePrompts['预言家'] || defaultRolePrompts['预言家'] || '';
            document.getElementById('witch-prompt').value = rolePrompts['女巫'] || defaultRolePrompts['女巫'] || '';
            
            gameState.settings = {
                discussionRounds: settings.discussion_rounds || 3,
                godMode: !isSpectator,
                spectatorMode: isSpectator
            };
            
            gameState.selectedCharacters = settings.selected_characters || [];
        }
    } catch (error) {
        console.error('Failed to load settings:', error);
    }
}

function renderCharacterGrid() {
    const grid = document.getElementById('character-grid');
    if (!grid) return;
    
    // 只在内容变化时重新渲染，避免闪动
    const currentHtml = grid.innerHTML;
    let newHtml = '';

    Object.entries(gameState.characters).forEach(([name, config]) => {
        const isSelected = gameState.selectedCharacters.includes(name);
        const isEditing = gameState.editingCharacter === name;
        
        if (isEditing) {
            // 编辑模式
            newHtml += `
                <div class="character-card editing" data-name="${name}">
                    <div class="edit-form">
                        <div class="avatar-upload">
                            <img src="/static/avatars/${config.avatar || 'default.svg'}" 
                                 alt="${name}" class="edit-avatar-preview" id="edit-avatar-preview-${name}"
                                 onerror="this.src='/static/avatars/default.svg'">
                            <input type="file" class="edit-avatar-file" id="edit-avatar-file-${name}" 
                                   accept="image/*" onchange="previewAvatar('${name}')" style="display:none">
                            <button class="upload-btn" onclick="document.getElementById('edit-avatar-file-${name}').click()">
                                选择头像
                            </button>
                            <span class="avatar-filename" id="edit-avatar-filename-${name}">${config.avatar || '使用默认头像'}</span>
                        </div>
                        <input type="text" class="edit-name-input" placeholder="角色名称..." 
                               id="edit-name-${name}" value="${name}">
                        <textarea class="edit-prompt-input" placeholder="角色提示词..." 
                                  id="edit-prompt-${name}">${config.prompt || ''}</textarea>
                        <div class="edit-actions">
                            <button onclick="saveCharacterEdit('${name}')">保存</button>
                            <button onclick="cancelCharacterEdit()">取消</button>
                        </div>
                    </div>
                </div>
            `;
        } else {
            // 展示模式
            newHtml += `
                <div class="character-card ${isSelected ? 'selected' : ''}" data-name="${name}">
                    <div class="card-main" onclick="toggleCharacter('${name}')">
                        <img src="/static/avatars/${config.avatar || 'default.svg'}" 
                             alt="${name}" class="character-avatar" 
                             onerror="this.src='/static/avatars/default.svg'">
                        <div class="character-name">${name}</div>
                        <div class="character-desc">点击选择/取消</div>
                    </div>
                    <div class="card-actions">
                        <button class="edit-btn" onclick="event.stopPropagation(); editCharacter('${name}')">编辑</button>
                        <button class="delete-btn" onclick="event.stopPropagation(); deleteCharacter('${name}')">删除</button>
                    </div>
                </div>
            `;
        }
    });

    // 只在内容变化时更新DOM
    if (currentHtml !== newHtml) {
        grid.innerHTML = newHtml;
    }
}

function toggleCharacter(name) {
    const index = gameState.selectedCharacters.indexOf(name);
    if (index > -1) {
        if (gameState.selectedCharacters.length > 5) {
            gameState.selectedCharacters.splice(index, 1);
        } else {
            alert('至少需要选择5个角色');
            return;
        }
    } else {
        if (gameState.selectedCharacters.length < 11) {
            gameState.selectedCharacters.push(name);
        } else {
            alert('最多只能选择11个角色');
            return;
        }
    }
    // 只更新选中状态，不重新渲染整个网格
    updateCharacterSelectionUI();
}

function updateCharacterSelectionUI() {
    const cards = document.querySelectorAll('.character-card');
    cards.forEach(card => {
        const name = card.dataset.name;
        if (name) {
            const isSelected = gameState.selectedCharacters.includes(name);
            card.classList.toggle('selected', isSelected);
        }
    });
}

function editCharacter(name) {
    gameState.editingCharacter = name;
    renderCharacterGrid();
}

function cancelCharacterEdit() {
    gameState.editingCharacter = null;
    renderCharacterGrid();
}

// 头像文件预览
function previewAvatar(name) {
    const fileInput = document.getElementById(`edit-avatar-file-${name}`);
    const preview = document.getElementById(`edit-avatar-preview-${name}`);
    const filename = document.getElementById(`edit-avatar-filename-${name}`);
    
    if (fileInput.files && fileInput.files[0]) {
        const file = fileInput.files[0];
        const reader = new FileReader();
        
        reader.onload = function(e) {
            preview.src = e.target.result;
            filename.textContent = file.name;
        };
        
        reader.readAsDataURL(file);
    }
}

// 上传头像文件到服务器
async function uploadAvatarFile(name, file) {
    const formData = new FormData();
    formData.append('avatar', file);
    formData.append('character', name);
    
    try {
        const response = await fetch('/api/upload-avatar', {
            method: 'POST',
            body: formData
        });
        const data = await response.json();
        return data.success ? data.filename : null;
    } catch (error) {
        console.error('上传头像失败:', error);
        return null;
    }
}

async function saveCharacterEdit(oldName) {
    const fileInput = document.getElementById(`edit-avatar-file-${oldName}`);
    const nameInput = document.getElementById(`edit-name-${oldName}`);
    const promptInput = document.getElementById(`edit-prompt-${oldName}`);
    
    const newName = nameInput.value.trim();
    if (!newName) {
        alert('角色名称不能为空');
        return;
    }
    
    // 如果改名了，检查新名字是否已存在
    if (newName !== oldName && gameState.characters[newName]) {
        alert('该角色名称已存在');
        return;
    }
    
    // 获取原来的配置
    const oldConfig = gameState.characters[oldName];
    let avatar = oldConfig.avatar;
    
    // 如果有选择新文件，上传它
    if (fileInput.files && fileInput.files[0]) {
        const filename = await uploadAvatarFile(newName, fileInput.files[0]);
        if (filename) {
            avatar = filename;
            console.log(`头像上传成功: ${filename}`);
        } else {
            console.error('头像上传失败');
        }
    }
    
    // 如果改名了，需要迁移数据
    if (newName !== oldName) {
        // 创建新角色
        gameState.characters[newName] = {
            prompt: promptInput.value,
            avatar: avatar
        };
        // 删除旧角色
        delete gameState.characters[oldName];
        
        // 更新已选角色列表
        const index = gameState.selectedCharacters.indexOf(oldName);
        if (index > -1) {
            gameState.selectedCharacters[index] = newName;
        }
    } else {
        // 只是更新配置
        gameState.characters[oldName] = {
            prompt: promptInput.value,
            avatar: avatar
        };
    }
    
    gameState.editingCharacter = null;
    renderCharacterGrid();
}

function addNewCharacter() {
    // 生成默认名称
    let index = 1;
    let newName = `新角色${index}`;
    while (gameState.characters[newName]) {
        index++;
        newName = `新角色${index}`;
    }
    
    // 添加新角色
    gameState.characters[newName] = {
        prompt: '',
        avatar: 'default.svg'
    };
    
    // 自动进入编辑模式
    gameState.editingCharacter = newName;
    renderCharacterGrid();
}

function deleteCharacter(name) {
    if (!confirm(`确定要删除角色 "${name}" 吗？`)) {
        return;
    }
    
    // 从已选列表中移除
    const index = gameState.selectedCharacters.indexOf(name);
    if (index > -1) {
        gameState.selectedCharacters.splice(index, 1);
    }
    
    // 删除角色
    delete gameState.characters[name];
    
    renderCharacterGrid();
}

async function saveCharacterConfig() {
    try {
        // 构建要保存的角色数据（包含avatar）
        const charactersToSave = {};
        for (const [name, config] of Object.entries(gameState.characters)) {
            charactersToSave[name] = {
                prompt: config.prompt,
                avatar: config.avatar || 'default.svg'
            };
        }
        
        const response = await fetch('/api/settings', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                characters: charactersToSave,
                selected_characters: gameState.selectedCharacters
            })
        });
        
        const data = await response.json();
        if (data.success && data.characters) {
            // 更新前端配置
            gameState.characters = data.characters;
        }
        
        showMainMenu();
    } catch (error) {
        console.error('Failed to save character config:', error);
        alert('保存失败');
    }
}

// ===== 视图模式 UI 更新 =====
function updateViewModeUI(isSpectator) {
    const leftLabel = document.querySelector('.view-mode-label.left');
    const rightLabel = document.querySelector('.view-mode-label.right');
    const desc = document.getElementById('view-mode-desc');
    
    if (isSpectator) {
        leftLabel.classList.remove('active');
        rightLabel.classList.add('active');
        desc.textContent = '只能看到白天的内容';
    } else {
        leftLabel.classList.add('active');
        rightLabel.classList.remove('active');
        desc.textContent = '显示所有玩家的身份';
    }
}

// 视图模式滑块事件监听
document.addEventListener('DOMContentLoaded', () => {
    const viewModeToggle = document.getElementById('view-mode-toggle');
    if (viewModeToggle) {
        viewModeToggle.addEventListener('change', (e) => {
            updateViewModeUI(e.target.checked);
        });
    }
});

// ===== 设置 =====
async function saveSettings() {
    // 只发送设置，不发送characters（避免覆盖头像配置）
    const isSpectator = document.getElementById('view-mode-toggle').checked;
    const settings = {
        discussion_rounds: parseInt(document.getElementById('discussion-rounds').value),
        god_mode: !isSpectator,
        spectator_mode: isSpectator,
        role_prompts: {
            '狼人': document.getElementById('wolf-prompt').value,
            '平民': document.getElementById('villager-prompt').value,
            '预言家': document.getElementById('seer-prompt').value,
            '女巫': document.getElementById('witch-prompt').value
        },
        selected_characters: gameState.selectedCharacters
        // 注意：不发送 characters，避免覆盖头像配置
    };

    try {
        const response = await fetch('/api/settings', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(settings)
        });
        
        const data = await response.json();
        if (data.success) {
            gameState.settings = {
                discussionRounds: settings.discussion_rounds,
                godMode: settings.god_mode,
                spectatorMode: settings.spectator_mode
            };
            showMainMenu();
        }
    } catch (error) {
        console.error('Failed to save settings:', error);
        alert('保存失败');
    }
}

// ===== 游戏控制 =====
async function startGame() {
    if (gameState.selectedCharacters.length < 5) {
        alert('请至少选择5个角色');
        return;
    }

    try {
        const response = await fetch('/api/game/start', {
            method: 'POST'
        });
        const data = await response.json();
        
        if (data.success) {
            showGameInterface();
        } else {
            alert(data.message || '游戏启动失败');
        }
    } catch (error) {
        console.error('Failed to start game:', error);
    }
}

function returnToMenu() {
    document.getElementById('game-over-modal').classList.add('hidden');
    showMainMenu();
}

// 阶段动画配置
const PHASE_CONFIG = {
    'night': {
        title: (day) => `第${day}天 · 夜幕降临`,
        subtext: '黑夜笼罩大地，狼人开始行动...',
        duration: 3000
    },
    'day': {
        title: (day) => `第${day}天 · 黎明破晓`,
        subtext: '阳光普照，村民们开始讨论...',
        duration: 3000
    },
    'wolf': {
        title: () => '狼人行动',
        subtext: '狼人们在黑暗中密谋...',
        duration: 2500
    },
    'seer': {
        title: () => '预言家行动',
        subtext: '预言家睁开双眼，窥探真相...',
        duration: 2500
    },
    'witch': {
        title: () => '女巫行动',
        subtext: '女巫在药水中寻找救赎或毁灭...',
        duration: 2500
    },
    'vote': {
        title: () => '投票时刻',
        subtext: '村民们将决定谁的命运...',
        duration: 2500
    },
    'death': {
        title: () => '有人倒下了',
        subtext: '生命的火焰熄灭了...',
        duration: 3000
    }
};

// 动画队列管理
let animationQueue = [];
let isAnimating = false;
let currentAnimationTimeout = null;

// 添加动画到队列
function queuePhaseAnimation(phase, day) {
    animationQueue.push({ phase, day });
    if (!isAnimating) {
        processAnimationQueue();
    }
}

// 处理动画队列
function processAnimationQueue() {
    if (animationQueue.length === 0) {
        isAnimating = false;
        // 队列结束，隐藏动画
        hidePhaseTransition();
        return;
    }
    
    isAnimating = true;
    const { phase, day } = animationQueue.shift();
    
    // 显示动画
    showPhaseTransitionImmediate(phase, day);
    
    // 获取动画持续时间
    const config = PHASE_CONFIG[phase] || PHASE_CONFIG['night'];
    
    // 设置定时器：先隐藏当前动画，再处理下一个
    currentAnimationTimeout = setTimeout(() => {
        hidePhaseTransition();
        // 短暂延迟后开始下一个动画
        setTimeout(() => {
            processAnimationQueue();
        }, 300);
    }, config.duration);
}

// 隐藏过场动画
function hidePhaseTransition() {
    const overlay = document.getElementById('transition-overlay');
    if (overlay) {
        overlay.classList.add('hidden');
    }
    clearPhaseEffects();
}

// 清除动画队列（用于紧急切换）
function clearAnimationQueue() {
    animationQueue = [];
    if (currentAnimationTimeout) {
        clearTimeout(currentAnimationTimeout);
        currentAnimationTimeout = null;
    }
    isAnimating = false;
    hidePhaseTransition();
}

// ===== 过场动画 =====
// 使用队列的版本（推荐）
function showPhaseTransition(phase, day) {
    queuePhaseAnimation(phase, day);
}

// 立即执行的版本（用于队列内部）
function showPhaseTransitionImmediate(phase, day) {
    const overlay = document.getElementById('transition-overlay');
    const text = document.getElementById('transition-text');
    const subtext = document.getElementById('transition-subtext');
    
    // 获取阶段配置
    const config = PHASE_CONFIG[phase] || PHASE_CONFIG['night'];
    
    // 清除所有阶段类
    overlay.classList.remove('hidden', 'night', 'day', 'wolf', 'seer', 'witch', 'vote', 'death');
    // 添加当前阶段类
    overlay.classList.add(phase);
    
    // 设置文字
    text.textContent = config.title(day);
    subtext.textContent = config.subtext;
    
    // 添加特效
    addPhaseEffects(phase);
}

// 添加阶段特效
function addPhaseEffects(phase) {
    const container = document.getElementById('effects-container');
    clearPhaseEffects();
    
    switch(phase) {
        case 'night':
            // 添加星星
            for (let i = 0; i < 50; i++) {
                const star = document.createElement('div');
                star.className = 'star';
                star.style.left = `${Math.random() * 100}%`;
                star.style.top = `${Math.random() * 100}%`;
                star.style.animationDelay = `${Math.random() * 2}s`;
                container.appendChild(star);
            }
            break;
        case 'wolf':
            // 添加血滴效果
            for (let i = 0; i < 20; i++) {
                const blood = document.createElement('div');
                blood.className = 'blood-drop';
                blood.style.left = `${Math.random() * 100}%`;
                blood.style.animationDelay = `${Math.random() * 2}s`;
                container.appendChild(blood);
            }
            break;
        case 'seer':
            // 添加神秘光点
            for (let i = 0; i < 30; i++) {
                const orb = document.createElement('div');
                orb.className = 'mystic-orb';
                orb.style.left = `${Math.random() * 100}%`;
                orb.style.top = `${Math.random() * 100}%`;
                orb.style.animationDelay = `${Math.random() * 3}s`;
                container.appendChild(orb);
            }
            break;
        case 'witch':
            // 添加气泡效果
            for (let i = 0; i < 25; i++) {
                const bubble = document.createElement('div');
                bubble.className = 'potion-bubble';
                bubble.style.left = `${Math.random() * 100}%`;
                bubble.style.animationDelay = `${Math.random() * 2}s`;
                container.appendChild(bubble);
            }
            break;
        case 'death':
            // 添加阴影效果
            for (let i = 0; i < 15; i++) {
                const shadow = document.createElement('div');
                shadow.className = 'death-shadow';
                shadow.style.left = `${Math.random() * 100}%`;
                shadow.style.top = `${Math.random() * 100}%`;
                shadow.style.animationDelay = `${Math.random() * 2}s`;
                container.appendChild(shadow);
            }
            break;
    }
}

// 清除特效
function clearPhaseEffects() {
    const container = document.getElementById('effects-container');
    if (container) {
        container.innerHTML = '';
    }
}

// ===== 聊天消息 =====
function addPlayerMessage(character, message, isNight) {
    // 旁观模式下不显示夜间消息
    if (gameState.viewMode === 'spectator' && isNight) {
        return;
    }

    const container = document.getElementById('chat-messages');
    const player = gameState.players.find(p => p.character === character);
    
    const messageEl = document.createElement('div');
    messageEl.className = 'message';
    
    const time = new Date().toLocaleTimeString('zh-CN', { 
        hour: '2-digit', 
        minute: '2-digit' 
    });
    
    messageEl.innerHTML = `
        <img src="${player ? player.avatar : '/static/avatars/default.svg'}" 
             alt="${character}" class="message-avatar"
             onerror="this.src='/static/avatars/default.svg'">
        <div class="message-content">
            <div class="message-header">
                <span class="message-author">${character}</span>
                <span class="message-time">${time}</span>
            </div>
            <div class="message-bubble">${escapeHtml(message)}</div>
        </div>
    `;
    
    container.appendChild(messageEl);
    scrollToBottom();
}

function addSystemMessage(message, type = 'info') {
    const container = document.getElementById('chat-messages');
    
    const messageEl = document.createElement('div');
    
    // 根据类型选择样式
    if (type === 'phase') {
        messageEl.className = 'message system-phase';
    } else if (type === 'death') {
        messageEl.className = 'message system-death';
    } else if (type === 'info') {
        messageEl.className = 'message system-info';
    } else {
        messageEl.className = 'message system';
    }
    
    messageEl.innerHTML = `
        <div class="message-content">
            <div class="message-bubble">${escapeHtml(message)}</div>
        </div>
    `;
    
    container.appendChild(messageEl);
    scrollToBottom();
}

// 添加阶段消息（带阶段样式）
function addPhaseMessage(phase, message) {
    const container = document.getElementById('chat-messages');
    
    const messageEl = document.createElement('div');
    messageEl.className = `message system-phase phase-${phase}`;
    
    messageEl.innerHTML = `
        <div class="message-content">
            <div class="message-bubble">${escapeHtml(message)}</div>
        </div>
    `;
    
    container.appendChild(messageEl);
    scrollToBottom();
}

function scrollToBottom() {
    const container = document.getElementById('chat-messages');
    container.scrollTop = container.scrollHeight;
}

// ===== 玩家列表 =====
function updatePlayerList() {
    const list = document.getElementById('player-list');
    list.innerHTML = '';
    
    gameState.players.forEach(player => {
        const item = document.createElement('div');
        item.className = `player-item ${player.is_alive ? '' : 'dead'}`;
        
        // 显示身份逻辑：
        // 1. 上帝模式 - 总是显示
        // 2. 游戏结束 - 显示所有人身份
        // 3. 旁观模式且游戏未结束 - 显示???
        // 4. 其他情况 - 显示???
        let roleDisplay;
        if (gameState.viewMode === 'god' || gameState.gameOver) {
            roleDisplay = player.role;
        } else {
            roleDisplay = '???';
        }
        
        item.innerHTML = `
            <img src="${player.avatar}" alt="${player.character}" class="player-avatar-small"
                 onerror="this.src='/static/avatars/default.svg'"
                 onclick="showCharacterInfo('${player.character}')">
            <div class="player-info">
                <div class="player-name">${player.character}</div>
                <div class="player-role">${roleDisplay}</div>
            </div>
        `;
        
        list.appendChild(item);
    });
    
    updatePhaseBadge();
}

function updatePhaseBadge() {
    const badge = document.getElementById('game-phase');
    const dayNumber = document.getElementById('day-number');
    
    badge.className = `phase-badge ${gameState.currentPhase}`;
    badge.textContent = gameState.currentPhase === 'night' ? '夜晚' : '白天';
    dayNumber.textContent = gameState.currentDay;
}

// ===== 日志 =====
// 敏感信息关键词（需要在旁观模式下隐藏或模糊化）
const SENSITIVE_KEYWORDS = [
    '狼人决定击杀',
    '预言家决定查验',
    '预言家查验结果',
    '女巫使用',
    '被狼人杀害',
    '被毒杀'
];

// 检查消息是否包含敏感信息
function containsSensitiveInfo(message) {
    return SENSITIVE_KEYWORDS.some(keyword => message.includes(keyword));
}

// 模糊化敏感消息
function obfuscateMessage(message) {
    // 将人名替换为???
    // 匹配中文名字（2-4个字符）
    return message.replace(/[\u4e00-\u9fa5]{2,4}/g, (match) => {
        // 保留关键词，替换人名
        if (['狼人', '预言家', '女巫', '平民', '好人'].includes(match)) {
            return match;
        }
        return '???';
    });
}

function addLog(message, type = 'info') {
    const container = document.getElementById('log-content');
    
    // 旁观模式下处理敏感信息
    if (gameState.viewMode === 'spectator' && !gameState.gameOver) {
        if (containsSensitiveInfo(message)) {
            // 模糊化消息
            message = obfuscateMessage(message);
        }
    }
    
    const logEl = document.createElement('div');
    logEl.className = `log-item ${type}`;
    
    const time = new Date().toLocaleTimeString('zh-CN', { 
        hour: '2-digit', 
        minute: '2-digit',
        second: '2-digit'
    });
    
    logEl.innerHTML = `
        <div class="log-time">${time}</div>
        <div>${escapeHtml(message)}</div>
    `;
    
    container.appendChild(logEl);
    container.scrollTop = container.scrollHeight;
}

// ===== 游戏事件处理 =====
function handlePlayerDeath(character, reason) {
    const player = gameState.players.find(p => p.character === character);
    if (player) {
        player.is_alive = false;
    }
    
    updatePlayerList();
    
    // 旁观模式下模糊化死亡消息中的人名
    let displayCharacter = character;
    if (gameState.viewMode === 'spectator' && !gameState.gameOver) {
        displayCharacter = '???';
    }
    
    // 使用死亡阶段样式显示死亡消息
    addPhaseMessage('death', `☠️ ${displayCharacter} ${reason}`);
    addLog(`${character} ${reason}`, 'death');
}

function handleVoteResult(votes, eliminated) {
    let voteStr = Object.entries(votes)
        .map(([voter, target]) => `${voter}→${target}`)
        .join(', ');
    
    addLog(`投票结果: ${voteStr}`, 'vote');
    
    if (eliminated) {
        addSystemMessage(`🗳️ ${eliminated} 被投票淘汰`, 'info');
        handlePlayerDeath(eliminated, '被投票淘汰');
    } else {
        addSystemMessage('🗳️ 投票结束，无人被淘汰', 'info');
    }
}

function showGameOver(winner) {
    const modal = document.getElementById('game-over-modal');
    const winnerText = document.getElementById('winner-text');
    const winnerDesc = document.getElementById('winner-desc');

    winnerText.textContent = winner === '狼人' ? '🐺 狼人阵营获胜！' : '⚔️ 好人阵营获胜！';
    winnerDesc.textContent = winner === '狼人'
        ? '狼人们成功欺骗了好人，统治了这个世界。'
        : '好人成功找出了所有狼人，维护了和平！';

    // 设置游戏结束状态
    gameState.gameOver = true;
    
    // 更新玩家列表以显示所有身份
    updatePlayerList();

    modal.classList.remove('hidden');
}

function closeGameOverModal(event) {
    if (!event || event.target.id === 'game-over-modal' || event.target.classList.contains('close-btn') || event.target.classList.contains('btn-secondary')) {
        document.getElementById('game-over-modal').classList.add('hidden');
        // 确保游戏结束后玩家列表显示所有身份
        if (gameState.gameOver) {
            updatePlayerList();
        }
    }
}

// ===== 视图模式切换 =====
function setViewMode(mode) {
    gameState.viewMode = mode;
    
    document.getElementById('view-god').classList.toggle('active', mode === 'god');
    document.getElementById('view-spectator').classList.toggle('active', mode === 'spectator');
    
    updatePlayerList();
    
    // 重新渲染消息（过滤夜间消息）
    if (mode === 'spectator') {
        document.getElementById('chat-messages').innerHTML = '';
        addSystemMessage('已切换到旁观模式 - 只能看到白天的内容');
    }
}

// ===== 角色信息弹窗 =====
function showCharacterInfo(characterName) {
    const player = gameState.players.find(p => p.character === characterName);
    if (!player) return;
    
    // 获取角色配置中的提示词
    const characterConfig = gameState.characters[characterName];
    const prompt = characterConfig ? characterConfig.prompt : '暂无提示词';
    
    // 获取角色显示
    const roleDisplay = gameState.viewMode === 'god' || !player.is_alive 
        ? player.role 
        : '???';
    
    // 填充弹窗内容
    document.getElementById('info-avatar').src = player.avatar;
    document.getElementById('info-avatar').alt = characterName;
    document.getElementById('info-name').textContent = characterName;
    document.getElementById('info-role').textContent = roleDisplay;
    document.getElementById('info-prompt').textContent = prompt;
    
    // 显示弹窗
    document.getElementById('character-info-modal').classList.remove('hidden');
}

function closeCharacterInfo(event) {
    if (!event || event.target.id === 'character-info-modal' || event.target.classList.contains('close-btn')) {
        document.getElementById('character-info-modal').classList.add('hidden');
    }
}

// ===== 工具函数 =====
function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

// 定期刷新游戏状态
setInterval(async () => {
    if (document.getElementById('game-interface').classList.contains('hidden')) {
        return;
    }
    
    try {
        const response = await fetch('/api/game/status');
        const data = await response.json();
        
        if (data.status === 'running') {
            gameState.players = data.players;
            gameState.currentDay = data.day;
            gameState.currentPhase = data.phase;
            updatePlayerList();
        }
    } catch (error) {
        console.error('Failed to fetch game status:', error);
    }
}, 5000);

// ===== 拖动调整布局宽度 =====
let isResizing = false;
let currentHandle = null;
let leftWidth = 260;
let rightWidth = 260;

function initResizeHandles() {
    const leftHandle = document.getElementById('resize-handle-left');
    const rightHandle = document.getElementById('resize-handle-right');
    const gameInterface = document.getElementById('game-interface');
    
    if (!leftHandle || !rightHandle) return;
    
    leftHandle.addEventListener('mousedown', (e) => {
        isResizing = true;
        currentHandle = 'left';
        leftHandle.classList.add('resizing');
        e.preventDefault();
    });
    
    rightHandle.addEventListener('mousedown', (e) => {
        isResizing = true;
        currentHandle = 'right';
        rightHandle.classList.add('resizing');
        e.preventDefault();
    });
    
    document.addEventListener('mousemove', (e) => {
        if (!isResizing) return;
        
        if (currentHandle === 'left') {
            leftWidth = Math.max(180, Math.min(400, e.clientX));
            gameInterface.style.gridTemplateColumns = `${leftWidth}px 8px minmax(0, 1fr) 8px ${rightWidth}px`;
        } else if (currentHandle === 'right') {
            const windowWidth = window.innerWidth;
            rightWidth = Math.max(180, Math.min(400, windowWidth - e.clientX));
            gameInterface.style.gridTemplateColumns = `${leftWidth}px 8px minmax(0, 1fr) 8px ${rightWidth}px`;
        }
    });
    
    document.addEventListener('mouseup', () => {
        if (isResizing) {
            isResizing = false;
            if (leftHandle) leftHandle.classList.remove('resizing');
            if (rightHandle) rightHandle.classList.remove('resizing');
            currentHandle = null;
        }
    });
}

// 初始化拖动功能
document.addEventListener('DOMContentLoaded', () => {
    initResizeHandles();
});
