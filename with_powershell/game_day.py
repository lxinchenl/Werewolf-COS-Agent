from ast import Tuple
import asyncio
import json
import os
import logging

from agentscope.agent import ReActAgent, UserAgent
from agentscope.memory import InMemoryMemory
from agentscope.formatter import (
    OpenAIChatFormatter,
    OpenAIMultiAgentFormatter,
    DashScopeChatFormatter
)
from agentscope.model import OpenAIChatModel
from agentscope.message import Msg
from agentscope.pipeline import MsgHub, fanout_pipeline
from agentscope.tool import Toolkit
from dotenv import load_dotenv
from typing import List, Dict, Optional, TYPE_CHECKING
from pydantic import BaseModel, Field

# 加载 .env 文件中的环境变量
load_dotenv()

# 避免循环导入，只在类型检查导入
if TYPE_CHECKING:
    from game import Player



class PlayerVoteModelCN(BaseModel):
    """玩家投票时的输出格式"""
    target: Optional[str] = Field(description="投票出局的玩家")


async def discuss_phase(
    alive_players: List[tuple["Player",str]],
    dead_player: Optional[str],
    max_discussion_round: int=1
) -> None:
    """白天讨论阶段 - MsgHub驱动
    """

    alive_players_str = [name for agent,name in alive_players]
    alive_players_str = ", ".join(alive_players_str)

    alive_players = [agent for agent,name in alive_players]

    dead = "昨晚是平安夜晚" if not dead_player else f"昨晚{dead_player}被杀了"
    announce = Msg(
        "system",
        f"""天亮了,{dead}\n
        剩余存活玩家：{alive_players_str}\n
        现在进入讨论阶段，请各位仔细分析,注意发言时不要描述动作,不要尝试用外部工具或函数，这是讨论阶段，不要投票""",
        "system"
    )


    # 通过消息中心建立狼人专属通信频道
    async with MsgHub(
        alive_players,
        enable_auto_broadcast=True,
        announcement=announce,
    ) as discuss_hub:
        # 讨论阶段
        for round_num in range(max_discussion_round):
            print(f"-----------第{round_num+1}轮讨论----------")
            round_has_speech = False  # 标记本轮是否有人发言
            
            for player in alive_players:
                response = await player(msg=announce)
                print('\n')
                # 检查是否有实际发言内容
                content = response.content if hasattr(response, 'content') else str(response)
                
                has_content = False
                if isinstance(content, list):
                    # 如果是列表，检查是否有非空元素
                    has_content = any(str(item).strip() for item in content if item)
                elif isinstance(content, str):
                    has_content = bool(content.strip())
                elif content:
                    has_content = bool(str(content).strip())
                
                if has_content:
                    round_has_speech = True
            
            # 如果本轮没人说话，跳出循环
            if not round_has_speech:
                print("本轮无人发言，讨论结束")
                break


async def vote_phase(
    alive_players: List["Player"],
) -> tuple[Optional["Player"], List["Player"]]:
    """投票阶段 - MsgHub驱动
    """


    vote_announce = Msg(
        "system",
        "请选择投票目标玩家",
        "system"
    )


    # 投票阶段：投票淘汰玩家
    out_votes = await fanout_pipeline(
        alive_players,
        msg=vote_announce,
        structured_model=PlayerVoteModelCN,
        enable_gather=True,
    )
    
    # 解析投票结果 - fanout_pipeline 返回的是 Msg 对象列表
    import json
    targets = []
    for vote_msg in out_votes:
        # 首先检查 metadata（structured_model 的结果在这里）
        if vote_msg.metadata and "target" in vote_msg.metadata:
            target = vote_msg.metadata["target"]
            if target:
                targets.append(target)
            continue
        
        # 从 Msg 对象中提取 content
        content = vote_msg.content
        if isinstance(content, str):
            try:
                data = json.loads(content)
                if data.get("target"):
                    targets.append(data["target"])
            except json.JSONDecodeError:
                continue
        elif isinstance(content, dict):
            if content.get("target"):
                targets.append(content["target"])
    
    # 统计投票结果
    from collections import Counter
    
    if not targets:
        print("玩家未达成投票目标玩家，本轮无人淘汰")
        return None, alive_players
    
    vote_count = Counter(targets)
    most_common = vote_count.most_common(2)
    
    # 检查是否有平票
    if len(most_common) > 1 and most_common[0][1] == most_common[1][1]:
        print("玩家未达成投票目标玩家，本轮无人淘汰")
        return None, alive_players
    else:
        # 确定投票目标玩家
        vote_target = most_common[0][0]
    print(f"玩家决定投票：{vote_target}（{most_common[0][1]} 票），本轮淘汰玩家：{vote_target}")
    
    # 从存活列表中移除被投票玩家
    remaining_alive = [p for p in alive_players if p != vote_target]
    
    return vote_target, remaining_alive
