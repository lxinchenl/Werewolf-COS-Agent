import asyncio
from game import WerewolfGame
import logging
logging.getLogger("agentscope").setLevel(logging.ERROR)  # 只显示错误
from prompt import (
    Liubei_prompt,
    Caocao_prompt,
    Sunquan_prompt,
    Sunce_prompt,
    Zhaoyun_prompt,
    Guanyu_promt,
    Zhangfei_prompt,
    Zhouyu_prompt,
    Zhugeliang_prompt,
    Simayi_prompt,
)
from colorama import Fore, Back, Style, init
init()  # Windows 需要
async def main():
    player_configs = [
        {"character": "刘备", "prompt": Liubei_prompt},
        {"character": "曹操", "prompt": Caocao_prompt},
        {"character": "孙权", "prompt": Sunquan_prompt},
        # {"character": "孙策", "prompt": Sunce_prompt},
        # {"character": "张飞", "prompt": Zhangfei_prompt},
        # {"character": "关羽", "prompt": Guanyu_promt},
        # {"character": "赵云", "prompt": Zhaoyun_prompt},
        # {"character": "周瑜", "prompt": Zhouyu_prompt},
        {"character": "诸葛亮", "prompt": Zhugeliang_prompt},
        {"character": "司马懿", "prompt": Simayi_prompt},
    ]
    
    GAME = WerewolfGame(player_configs)
    GAME.create_agents()
    winner = await GAME.run_game()  # ← 加上 await
    print(Back.RED + Fore.WHITE +f"!!!!!!!!!游戏结束！{winner}阵营获胜！")

if __name__ == "__main__":
    asyncio.run(main())
