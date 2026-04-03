"""
狼人杀游戏 Web 服务器
提供API接口和静态文件服务
"""
import asyncio
import json
import os
import sys
from datetime import datetime
from flask import Flask, render_template, jsonify, request, send_from_directory
from flask_cors import CORS
from flask_socketio import SocketIO, emit
from werkzeug.utils import secure_filename
import threading
import queue

from game import WerewolfGame
from prompt import (
    Liubei_prompt, Caocao_prompt, Sunquan_prompt, Sunce_prompt,
    Zhaoyun_prompt, Guanyu_promt, Zhangfei_prompt, Zhouyu_prompt,
    Zhugeliang_prompt, Simayi_prompt,
    Wolve_prompt, Villager_prompt, Seer_prompt, Witch_prompt
)

app = Flask(__name__, static_folder='static', template_folder='templates')
CORS(app)
socketio = SocketIO(app, cors_allowed_origins="*", async_mode='threading')

# 游戏实例
GAME = None
GAME_THREAD = None
MESSAGE_QUEUE = queue.Queue()

# 配置文件路径
CONFIG_FILE = os.path.join(os.path.dirname(__file__), 'game_config.json')

# 默认角色配置
DEFAULT_CHARACTERS = {
    "刘备": {"prompt": Liubei_prompt, "avatar": "liubei.jpg", "editable": True},
    "曹操": {"prompt": Caocao_prompt, "avatar": "caocao.jpg", "editable": True},
    "孙权": {"prompt": Sunquan_prompt, "avatar": "sunquan.jpg", "editable": True},
    "孙策": {"prompt": Sunce_prompt, "avatar": "sunce.jpg", "editable": True},
    "赵云": {"prompt": Zhaoyun_prompt, "avatar": "zhaoyun.jpg", "editable": True},
    "关羽": {"prompt": Guanyu_promt, "avatar": "guanyu.jpg", "editable": True},
    "张飞": {"prompt": Zhangfei_prompt, "avatar": "zhangfei.jpg", "editable": True},
    "周瑜": {"prompt": Zhouyu_prompt, "avatar": "zhouyu.jpg", "editable": True},
    "诸葛亮": {"prompt": Zhugeliang_prompt, "avatar": "zhugeliang.jpg", "editable": True},
    "司马懿": {"prompt": Simayi_prompt, "avatar": "simayi.jpg", "editable": True},
}

# 加载配置
def load_config():
    """从文件加载配置"""
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                saved_config = json.load(f)
                # 合并默认配置和保存的配置
                characters = DEFAULT_CHARACTERS.copy()
                if 'characters' in saved_config:
                    for name, config in saved_config['characters'].items():
                        if name in characters:
                            characters[name].update(config)
                        else:
                            characters[name] = config
                
                settings = {
                    "discussion_rounds": saved_config.get('discussion_rounds', 3),
                    "god_mode": saved_config.get('god_mode', True),
                    "spectator_mode": saved_config.get('spectator_mode', False),
                    "selected_characters": saved_config.get('selected_characters', 
                        ["刘备", "曹操", "孙权", "诸葛亮", "司马懿"]),
                    "role_prompts": saved_config.get('role_prompts', {
                        "狼人": "",
                        "平民": "",
                        "预言家": "",
                        "女巫": ""
                    })
                }
                return characters, settings
        except Exception as e:
            print(f"加载配置失败: {e}")
    
    return DEFAULT_CHARACTERS.copy(), {
        "discussion_rounds": 3,
        "god_mode": True,
        "spectator_mode": False,
        "selected_characters": ["刘备", "曹操", "孙权", "诸葛亮", "司马懿"],
        "role_prompts": {
            "狼人": "",
            "平民": "",
            "预言家": "",
            "女巫": ""
        }
    }

def save_config_to_file():
    """保存配置到文件"""
    config = {
        'characters': AVAILABLE_CHARACTERS,
        'discussion_rounds': GAME_SETTINGS['discussion_rounds'],
        'god_mode': GAME_SETTINGS['god_mode'],
        'spectator_mode': GAME_SETTINGS['spectator_mode'],
        'selected_characters': GAME_SETTINGS['selected_characters'],
        'role_prompts': GAME_SETTINGS['role_prompts']
    }
    try:
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(config, f, ensure_ascii=False, indent=2)
        return True
    except Exception as e:
        print(f"保存配置失败: {e}")
        return False

# 初始化配置
AVAILABLE_CHARACTERS, GAME_SETTINGS = load_config()


class GameEventHandler:
    """游戏事件处理器，用于捕获游戏内事件并发送到前端"""
    
    @staticmethod
    def on_phase_change(phase, day):
        """阶段切换事件"""
        socketio.emit('phase_change', {
            'phase': phase,
            'day': day,
            'timestamp': datetime.now().isoformat()
        })
    
    @staticmethod
    def on_player_speak(character, message, is_night=False):
        """玩家发言事件"""
        socketio.emit('player_message', {
            'character': character,
            'message': message,
            'is_night': is_night,
            'timestamp': datetime.now().isoformat()
        })
    
    @staticmethod
    def on_system_message(message, message_type='info'):
        """系统消息事件"""
        socketio.emit('system_message', {
            'message': message,
            'type': message_type,
            'timestamp': datetime.now().isoformat()
        })
    
    @staticmethod
    def on_player_death(character, reason):
        """玩家死亡事件"""
        socketio.emit('player_death', {
            'character': character,
            'reason': reason,
            'timestamp': datetime.now().isoformat()
        })
    
    @staticmethod
    def on_vote_result(votes, eliminated):
        """投票结果事件"""
        socketio.emit('vote_result', {
            'votes': votes,
            'eliminated': eliminated,
            'timestamp': datetime.now().isoformat()
        })
    
    @staticmethod
    def on_game_end(winner):
        """游戏结束事件"""
        socketio.emit('game_end', {
            'winner': winner,
            'timestamp': datetime.now().isoformat()
        })


def run_game_async():
    """在后台线程运行游戏"""
    global GAME
    
    async def game_loop():
        try:
            # 创建游戏配置
            player_configs = []
            for char in GAME_SETTINGS["selected_characters"]:
                if char in AVAILABLE_CHARACTERS:
                    player_configs.append({
                        "character": char,
                        "prompt": AVAILABLE_CHARACTERS[char]["prompt"]
                    })
            
            if len(player_configs) < 5:
                socketio.emit('error', {'message': '至少需要5个玩家'})
                return
            
            GAME = WerewolfGame(player_configs, discussion_rounds=GAME_SETTINGS.get('discussion_rounds', 3))
            
            # 注入事件处理器
            GAME.event_handler = GameEventHandler()
            
            GAME.create_agents()
            
            # 发送游戏开始事件
            socketio.emit('game_start', {
                'players': [
                    {
                        'character': p.character,
                        'role': p.role if GAME_SETTINGS["god_mode"] else "???",
                        'is_alive': p.is_alive,
                        'avatar': f"/static/avatars/{AVAILABLE_CHARACTERS.get(p.character, {}).get('avatar', 'default.jpg')}"
                    }
                    for p in GAME.state.players
                ]
            })
            
            winner = await GAME.run_game()
            socketio.emit('game_end', {'winner': winner})
            
        except Exception as e:
            socketio.emit('error', {'message': str(e)})
    
    asyncio.run(game_loop())


@app.route('/')
def index():
    """主页面"""
    return render_template('index.html')


@app.route('/api/characters')
def get_characters():
    """获取可用角色列表"""
    return jsonify({
        'characters': [
            {
                'name': name,
                'avatar': f"/static/avatars/{info['avatar']}",
                'selected': name in GAME_SETTINGS['selected_characters']
            }
            for name, info in AVAILABLE_CHARACTERS.items()
        ]
    })


@app.route('/api/settings', methods=['GET', 'POST'])
def settings():
    """获取或更新游戏设置"""
    global GAME_SETTINGS, AVAILABLE_CHARACTERS
    
    if request.method == 'POST':
        data = request.json
        
        # 更新角色配置（只更新提示词，保留头像）
        if 'characters' in data:
            for name, config in data['characters'].items():
                if name in AVAILABLE_CHARACTERS:
                    # 只更新prompt，保留avatar
                    if 'prompt' in config:
                        AVAILABLE_CHARACTERS[name]['prompt'] = config['prompt']
                    # 如果明确提供了avatar且不为空，才更新
                    if 'avatar' in config and config['avatar'] and len(config['avatar']) > 4:
                        AVAILABLE_CHARACTERS[name]['avatar'] = config['avatar']
                else:
                    AVAILABLE_CHARACTERS[name] = config
        
        if 'discussion_rounds' in data:
            GAME_SETTINGS['discussion_rounds'] = data['discussion_rounds']
        if 'god_mode' in data:
            GAME_SETTINGS['god_mode'] = data['god_mode']
        if 'spectator_mode' in data:
            GAME_SETTINGS['spectator_mode'] = data['spectator_mode']
        if 'selected_characters' in data:
            GAME_SETTINGS['selected_characters'] = data['selected_characters']
        if 'role_prompts' in data:
            GAME_SETTINGS['role_prompts'].update(data['role_prompts'])
        
        # 保存到文件
        save_config_to_file()
        
        return jsonify({'success': True, 'settings': GAME_SETTINGS, 'characters': AVAILABLE_CHARACTERS})
    
    # 返回默认职业提示词
    default_role_prompts = {
        '狼人': Wolve_prompt,
        '平民': Villager_prompt,
        '预言家': Seer_prompt,
        '女巫': Witch_prompt
    }
    
    return jsonify({
        'settings': GAME_SETTINGS,
        'characters': AVAILABLE_CHARACTERS,
        'default_role_prompts': default_role_prompts
    })


@app.route('/api/game/start', methods=['POST'])
def start_game():
    """开始游戏"""
    global GAME_THREAD
    
    if GAME_THREAD and GAME_THREAD.is_alive():
        return jsonify({'success': False, 'message': '游戏正在进行中'})
    
    GAME_THREAD = threading.Thread(target=run_game_async)
    GAME_THREAD.daemon = True
    GAME_THREAD.start()
    
    return jsonify({'success': True})


@app.route('/api/game/status')
def game_status():
    """获取游戏状态"""
    if GAME is None:
        return jsonify({'status': 'not_started'})
    
    return jsonify({
        'status': 'running' if GAME_THREAD and GAME_THREAD.is_alive() else 'ended',
        'day': GAME.state.day,
        'phase': GAME.state.phase,
        'players': [
            {
                'character': p.character,
                'role': p.role if GAME_SETTINGS["god_mode"] else "???",
                'is_alive': p.is_alive,
                'avatar': f"/static/avatars/{AVAILABLE_CHARACTERS.get(p.character, {}).get('avatar', 'default.jpg')}"
            }
            for p in GAME.state.players
        ]
    })


@app.route('/static/avatars/<path:filename>')
def serve_avatar(filename):
    """提供头像文件"""
    avatar_dir = os.path.join(app.static_folder, 'avatars')
    
    # 如果文件不存在，返回默认头像
    file_path = os.path.join(avatar_dir, filename)
    if not os.path.exists(file_path):
        # 尝试使用同名但不同扩展名的文件
        base_name = os.path.splitext(filename)[0]
        for ext in ['.svg', '.png', '.jpg', '.jpeg']:
            alt_path = os.path.join(avatar_dir, base_name + ext)
            if os.path.exists(alt_path):
                return send_from_directory(avatar_dir, base_name + ext)
        # 如果都找不到，返回默认头像
        default_path = os.path.join(avatar_dir, 'default.svg')
        if os.path.exists(default_path):
            return send_from_directory(avatar_dir, 'default.svg')
    
    return send_from_directory('static/avatars', filename)


@app.route('/api/upload-avatar', methods=['POST'])
def upload_avatar():
    """上传角色头像"""
    if 'avatar' not in request.files:
        return jsonify({'success': False, 'message': '没有文件'})
    
    file = request.files['avatar']
    character = request.form.get('character', 'unknown')
    
    if file.filename == '':
        return jsonify({'success': False, 'message': '没有选择文件'})
    
    # 检查文件类型
    allowed_extensions = {'png', 'jpg', 'jpeg', 'gif', 'svg', 'webp'}
    ext = file.filename.rsplit('.', 1)[1].lower() if '.' in file.filename else ''
    
    if ext not in allowed_extensions:
        return jsonify({'success': False, 'message': '不支持的文件类型'})
    
    # 保存文件
    filename = secure_filename(f"{character}.{ext}")
    avatar_dir = os.path.join(app.static_folder, 'avatars')
    os.makedirs(avatar_dir, exist_ok=True)
    
    filepath = os.path.join(avatar_dir, filename)
    file.save(filepath)
    
    # 更新角色配置
    if character in AVAILABLE_CHARACTERS:
        AVAILABLE_CHARACTERS[character]['avatar'] = filename
        save_config_to_file()
    
    return jsonify({'success': True, 'filename': filename})


@socketio.on('connect')
def handle_connect():
    """客户端连接"""
    print('Client connected')
    emit('connected', {'data': 'Connected to Werewolf Game Server'})


@socketio.on('disconnect')
def handle_disconnect():
    """客户端断开连接"""
    print('Client disconnected')


if __name__ == '__main__':
    # 创建必要的目录
    os.makedirs('static/avatars', exist_ok=True)
    os.makedirs('templates', exist_ok=True)
    os.makedirs('static/css', exist_ok=True)
    os.makedirs('static/js', exist_ok=True)
    
    print("=" * 50)
    print("狼人杀游戏服务器启动")
    print("访问 http://localhost:5000 开始游戏")
    print("=" * 50)
    
    socketio.run(app, host='0.0.0.0', port=5000, debug=True, use_reloader=False)
