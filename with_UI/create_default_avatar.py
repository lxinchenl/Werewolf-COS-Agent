"""
创建默认头像
"""
from PIL import Image, ImageDraw
import os

def create_default_avatar():
    # 创建 200x200 的图像
    size = 200
    img = Image.new('RGB', (size, size), color='#6c5ce7')
    draw = ImageDraw.Draw(img)
    
    # 绘制圆形背景
    margin = 10
    draw.ellipse([margin, margin, size-margin, size-margin], fill='#a29bfe')
    
    # 绘制简化的用户图标（圆形头 + 半圆形身体）
    # 头部
    head_size = 60
    head_x = size // 2
    head_y = 80
    draw.ellipse(
        [head_x - head_size//2, head_y - head_size//2,
         head_x + head_size//2, head_y + head_size//2],
        fill='white'
    )
    
    # 身体（半圆形）
    body_width = 100
    body_height = 50
    body_y = 140
    draw.arc(
        [head_x - body_width//2, body_y - body_height,
         head_x + body_width//2, body_y + body_height],
        start=0, end=180, fill='white', width=20
    )
    
    # 保存
    avatar_dir = os.path.join(os.path.dirname(__file__), 'static', 'avatars')
    os.makedirs(avatar_dir, exist_ok=True)
    
    img.save(os.path.join(avatar_dir, 'default.jpg'), 'JPEG', quality=95)
    img.save(os.path.join(avatar_dir, 'default.png'), 'PNG')
    
    print(f"默认头像已创建: {os.path.join(avatar_dir, 'default.jpg')}")

if __name__ == '__main__':
    create_default_avatar()
