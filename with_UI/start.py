"""
狼人杀游戏启动脚本
"""
import os
import sys

def check_dependencies():
    """检查依赖是否已安装"""
    try:
        import flask
        import flask_socketio
        import flask_cors
        print("✓ Web依赖检查通过")
    except ImportError:
        print("✗ 缺少依赖，正在安装...")
        os.system(f"{sys.executable} -m pip install -r requirements.txt")
        print("✓ 依赖安装完成")

def create_directories():
    """创建必要的目录"""
    directories = [
        'static/avatars',
        'static/css',
        'static/js',
        'templates'
    ]
    for directory in directories:
        os.makedirs(directory, exist_ok=True)
    print("✓ 目录结构检查完成")

def create_default_avatar():
    """创建默认头像（如果不存在）"""
    avatar_path = os.path.join('static', 'avatars', 'default.jpg')
    if os.path.exists(avatar_path):
        return
    
    try:
        from PIL import Image, ImageDraw
        size = 200
        img = Image.new('RGB', (size, size), color='#6c5ce7')
        draw = ImageDraw.Draw(img)
        
        margin = 10
        draw.ellipse([margin, margin, size-margin, size-margin], fill='#a29bfe')
        
        head_size = 60
        head_x = size // 2
        head_y = 80
        draw.ellipse(
            [head_x - head_size//2, head_y - head_size//2,
             head_x + head_size//2, head_y + head_size//2],
            fill='white'
        )
        
        body_width = 100
        body_height = 50
        body_y = 140
        draw.arc(
            [head_x - body_width//2, body_y - body_height,
             head_x + body_width//2, body_y + body_height],
            start=0, end=180, fill='white', width=20
        )
        
        img.save(avatar_path, 'JPEG', quality=95)
        print("✓ 默认头像已创建")
    except Exception as e:
        print(f"✗ 创建默认头像失败: {e}")

def main():
    print("=" * 50)
    print("三国狼人杀 - 启动程序")
    print("=" * 50)
    
    # 检查依赖
    check_dependencies()
    
    # 创建目录
    create_directories()
    
    # 创建默认头像
    create_default_avatar()
    
    print("\n正在启动服务器...")
    print("访问 http://localhost:5000 开始游戏\n")
    
    # 启动应用
    from app import app, socketio
    socketio.run(app, host='0.0.0.0', port=5000, debug=True, use_reloader=False)

if __name__ == '__main__':
    main()
