from ast import Tuple
import asyncio
import json
import os
import logging
from datetime import datetime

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
from colorama import Fore, Back, Style, init
init()  # Windows 需要
# 加载 .env 文件中的环境变量
load_dotenv()

# 避免循环导入，只在类型检查导入
if TYPE_CHECKING:
    from game import Player


def extract_speech_content(response) -> str:
    """从Agent响应中提取实际的发言内容（过滤thinking）
    
    Args:
        response: Agent的响应对象
        
    Returns:
        提取的发言文本
    """
    if not response:
        return ""
    
    content = getattr(response, 'content', None)
    if not content:
        return ""
    
    # 处理列表类型的content（包含thinking和speech块）
    if isinstance(content, list):
        speech_parts = []
        for item in content:
            if isinstance(item, dict):
                # 如果是字典，检查type字段
                if item.get('type') == 'text':
                    speech_text = item.get('text', '').strip()
                    if speech_text:
                        speech_parts.append(speech_text)
                elif item.get('type') == 'thinking':
                    # 跳过thinking类型的内容
                    continue
                elif 'speech' in item:
                    # 可能是 {speech: "..."} 格式
                    speech_text = str(item['speech']).strip()
                    if speech_text:
                        speech_parts.append(speech_text)
            elif isinstance(item, str):
                # 尝试解析JSON字符串
                try:
                    data = json.loads(item)
                    if isinstance(data, dict):
                        if 'speech' in data:
                            speech_text = str(data['speech']).strip()
                            if speech_text:
                                speech_parts.append(speech_text)
                        elif data.get('type') == 'speech':
                            speech_text = data.get('text', '').strip()
                            if speech_text:
                                speech_parts.append(speech_text)
                except json.JSONDecodeError:
                    # 不是JSON，直接添加字符串
                    if item.strip():
                        speech_parts.append(item.strip())
        return " ".join(speech_parts)
    
    # 处理字符串类型的content
    elif isinstance(content, str):
        # 尝试解析JSON
        try:
            data = json.loads(content)
            if isinstance(data, dict):
                if 'speech' in data:
                    return str(data['speech']).strip()
                elif data.get('type') == 'speech':
                    return data.get('text', '').strip()
        except json.JSONDecodeError:
            pass
        # 如果不是JSON，返回原字符串
        return content.strip()
    
    # 处理字典类型的content
    elif isinstance(content, dict):
        if 'speech' in content:
            return str(content['speech']).strip()
        elif content.get('type') == 'speech':
            return content.get('text', '').strip()
    
    return ""


class DiscussionModelCN(BaseModel):
    """狼人讨论时的输出格式"""
    thinking: str = Field(description="内心思考")
    speech: str = Field(description="说出口的话")


class WerewolfKillModelCN(BaseModel):
    """狼人投票时的输出格式"""
    target: Optional[str] = Field(description="击杀目标玩家姓名")

class SeerCheckModelCN(BaseModel):
    """预言家验人时的输出格式"""
    target: str = Field(description="查验目标玩家姓名")

"""女巫阶段 - 单女巫逻辑"""


class WitchActModelCN(BaseModel):
    """女巫行动时的输出格式"""
    use_antidote: bool = Field(description="是否使用解药救人，True表示使用，False表示不使用")
    poison_target: Optional[str] = Field(description="毒杀玩家姓名（None表示不适用毒药）")
    
class WitchActionResult(BaseModel):
    """女巫行动结果"""
    saved_player: Optional[str] = Field(default=None, description="被救活的玩家姓名（None表示未使用解药）")
    poisoned_player: Optional[str] = Field(default=None, description="被毒杀的玩家（None表示未使用毒药）")
    antidote_used: bool = Field(default=False, description="是否使用了解药")
    poison_used: bool = Field(default=False, description="是否使用了毒药")
    antidote_left: int = Field(default=0, description="剩余解药数量")
    poison_left: int = Field(default=0, description="剩余毒药数量")



async def werewolf_phase(
    wolves: List["Player"],
    alive_players: List[str],
    max_discussion_round: int
) -> tuple[Optional[str], List[str]]:
    """狼人阶段 - 展示消息驱动的协作模式
    
    Args:
        wolves: 狼人玩家列表
        alive_players: 存活玩家名字列表（如["刘备", "曹操", "孙权"]）
        max_discussion_round: 最大讨论轮数
    
    Returns:
        (被杀者姓名, 剩余存活者列表) 如果平票则返回 (None, 原列表)
    """
    if not wolves:
        print("........狼人已死亡........")
        return None, alive_players
    
    # 发送狼人阶段动画事件
    try:
        from app import socketio
        socketio.emit('phase_change', {
            'phase': 'wolf',
            'day': 0,
            'timestamp': datetime.now().isoformat()
        })
    except:
        pass
    
    print("\n")
    print(Back.RED + Fore.WHITE +"!!!!!!!!!狼人开始行动!!!!!!!!!!")
    print("\n")

    alive_players_str = ", ".join(alive_players)
    
    announce = Msg(
        "system",
        f"狼人们，请讨论今晚的击杀目标。存活玩家：{alive_players_str}",
        "system"
    )

    kill_announce = Msg(
        "system",
        "请选择击杀目标，可以选择空刀，也可以输出玩家姓名",
        "system"
    )

    # 通过消息中心建立狼人专属通信频道
    async with MsgHub(
        wolves,
        enable_auto_broadcast=True,
        announcement=announce,
    ) as werewolves_hub:
        # 讨论阶段：狼人通过消息交换策略

        if len(wolves) == 1:
            max_discussion_round = 1
        for round_num in range(max_discussion_round):
            print(f"-----------第{round_num+1}轮讨论----------")
            round_has_speech = False  # 标记本轮是否有人发言
            

            for wolf in wolves:
                # 每个狼人发言，使用结构化输出

                if round_num == 0:

                    response = await wolf(msg=announce)
                else:

                    in_msg = Msg(
                        "system",
                        "现在仍然是狼人讨论阶段，轮到到你发言了，根据你们交流的历史和你的记忆，斟酌接下来你要说什么，当然你也可以选择沉默",
                        "system"
                    )
                    response = await wolf(msg=in_msg)
                print("\n")
                
                # 提取实际的发言内容（过滤thinking）
                message_text = extract_speech_content(response)
                
                if message_text:
                    round_has_speech = True
                    # 获取狼人名称并发送消息到前端
                    wolf_name = getattr(wolf, 'name', '未知狼人')
                    # 通过socket发送消息
                    try:
                        from app import socketio
                        socketio.emit('player_message', {
                            'character': wolf_name,
                            'message': message_text[:300],
                            'is_night': True,
                            'timestamp': datetime.now().isoformat()
                        })
                    except:
                        pass
            
            # 如果本轮没人说话，跳出循环
            if not round_has_speech:
                print("本轮无人发言，讨论结束")
                break
        


        print(Back.RED + Fore.WHITE +"!!!!!!!!!狼人开始投票刀人!!!!!!!!!!")

        # 投票阶段：收集并统计狼人的击杀决策
        werewolves_hub.set_auto_broadcast(False)
        kill_votes = await fanout_pipeline(
            wolves,
            msg=kill_announce,
            structured_model=WerewolfKillModelCN,
            enable_gather=True,
        )
        
        # 解析投票结果 - fanout_pipeline 返回的是 Msg 对象列表
        import json
        targets = []
        for vote_msg in kill_votes:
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
            print("狼人未达成击杀目标")
            return None, alive_players
        
        vote_count = Counter(targets)
        most_common = vote_count.most_common(2)
        
        # 检查是否有平票
        if len(most_common) > 1 and most_common[0][1] == most_common[1][1]:
            # print(f"狼人投票平票：{most_common[0][0]} 和 {most_common[1][0]} 各得 {most_common[0][1]} 票")
            # 平票时随机选择一个
            import random
            tied_targets = [target for target, count in vote_count.items() if count == most_common[0][1]]
            kill_target = random.choice(tied_targets)
            # print(f"随机选择击杀：{kill_target}")
        else:
            # 确定击杀目标
            kill_target = most_common[0][0]
        print(Back.RED + Fore.WHITE +f"狼人决定击杀：{kill_target}（{most_common[0][1]} 票）")
        
        # 发送系统消息到前端
        try:
            from app import socketio
            socketio.emit('system_message', {
                'message': f'狼人决定击杀：{kill_target}',
                'type': 'info',
                'timestamp': datetime.now().isoformat()
            })
        except:
            pass
        
        # 从存活列表中移除被杀者
        remaining_alive = [p for p in alive_players if p != kill_target]
        
        return kill_target, remaining_alive


async def seer_phase(seers:List[Tuple("Player",str)],all_players:List[str])->Optional[str]:
    if not seers:
        print("........预言家已死亡........")
        return None
    
    # 发送预言家阶段动画事件
    try:
        from app import socketio
        socketio.emit('phase_change', {
            'phase': 'seer',
            'day': 0,
            'timestamp': datetime.now().isoformat()
        })
    except:
        pass

    
    for seer,name in seers:       # 每个预言家发言，使用结构化输出
        other_players = [player for player in all_players if player != name]
        other_players = ",".join(other_players)

        announce = Msg(
            "system",
            f"""【夜晚阶段-仅思考】你是预言家，正在决定今晚查验谁。\n"
            其他玩家：{other_players}\n\n
            注意：这是你的思考过程，不要描写环境，不要描写动作""",
            "system"
        )

        response = await seer(msg=announce)
        
        # 提取预言家发言并发送到前端
        message_text = extract_speech_content(response)
        if message_text:
            try:
                from app import socketio
                socketio.emit('player_message', {
                    'character': name,
                    'message': message_text[:300],
                    'is_night': True,
                    'timestamp': datetime.now().isoformat()
                })
            except:
                pass

    seers = [agent for agent,name in seers]
    print(Back.YELLOW + Fore.WHITE +"........预言家开始验人........")

    check_announce = Msg(
        "system",
        "【验人投票】请输出你要查验的玩家姓名（仅输出名字，不要多说）。",
        "system"
    )


    # 预言家开始投票验人
    check_votes = await fanout_pipeline(
        seers,
        msg=check_announce,
        structured_model=SeerCheckModelCN,
        enable_gather=True,
    )


    import json
    targets = []
    for vote_msg in check_votes:        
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
        print("未选择验证对象")
        return None
    
    vote_count = Counter(targets)
    most_common = vote_count.most_common(2)
    
    # 检查是否有平票
    if len(most_common) > 1 and most_common[0][1] == most_common[1][1]:
        # print(f"预言家投票平票：{most_common[0][0]} 和 {most_common[1][0]} 各得 {most_common[0][1]} 票")
        # 平票时随机选择一个
        import random
        tied_targets = [target for target, count in vote_count.items() if count == most_common[0][1]]
        check_target = random.choice(tied_targets)
        # print(f"随机选择查验：{check_target}")
    else:
        # 确定查验目标
        check_target = most_common[0][0]
    print(Back.YELLOW + Fore.WHITE +f"........预言家决定查验：{check_target}（{most_common[0][1]} 票）........")
    
    # 发送预言家验人结果到前端
    try:
        from app import socketio
        socketio.emit('system_message', {
            'message': f'预言家决定查验：{check_target}',
            'type': 'info',
            'timestamp': datetime.now().isoformat()
        })
    except:
        pass
    
    return check_target
    









async def witch_phase(
    witchs: List[Tuple("Player",str)],
    alive_players: List[str],
    antidote: int,
    poison: int,
    dead_player: Optional[str] = None
) -> WitchActionResult:
    """女巫阶段 - 单女巫逻辑
    
    处理女巫的行动，包括使用解药救人或使用毒药杀人。
    解药和毒药不能在同一晚同时使用。
    
    Args:
        witchs: 女巫Agent列表（元组列表）
        alive_players: 存活玩家名字列表
        antidote: 解药数量
        poison: 毒药数量
        dead_player: 被狼人击杀的玩家（None表示平安夜）
    
    Returns:
        WitchActionResult: 女巫行动结果
    """
    
    # 发送女巫阶段动画事件
    try:
        from app import socketio
        socketio.emit('phase_change', {
            'phase': 'witch',
            'day': 0,
            'timestamp': datetime.now().isoformat()
        })
    except:
        pass
    
    if not witchs:
        print("........女巫已死亡........")
        return WitchActionResult()
    
    # 获取女巫（单女巫逻辑）
    witch_agent, witch_name = witchs[0]
    print(Back.MAGENTA + Fore.WHITE +f"========女巫({witch_name})行动阶段========")
    
    # 检查女巫是否还有药水
    if antidote == 0 and poison == 0:
        print(Back.MAGENTA + Fore.WHITE +"f女巫已用完所有药水，跳过行动")
        return WitchActionResult(antidote_left=0, poison_left=0)
    
    # 构建存活玩家列表（排除女巫自己）
    other_players = [p for p in alive_players if p != witch_name]
    
    # 构建提示信息
    info_lines = [
        f"夜晚行动阶段，注意这不是白天发言阶段",
        f"你是女巫",
        f"当前存活玩家：{', '.join(alive_players)}",
        f"你拥有的药水：解药x{antidote}，毒药x{poison}",
    ]
    
    if dead_player:
        info_lines.append(f"今晚被狼人袭击的玩家是：{dead_player}")
    else:
        info_lines.append("今晚是平安夜，没有玩家被狼人袭击")
    
    info_str = "\n".join(info_lines)
    
    # 构建行动提示
    action_prompt = f"""{info_str}

【行动规则】
1. 解药可以救活今晚被狼人击杀的玩家（如果有的话）
2. 毒药可以毒杀一名玩家
3. 解药和毒药不能在同一晚同时使用
4. 每种药水只能使用一次
5. 你可以选择不使用任何药水


【你的判断】
1.你要仔细斟酌你的行动产生的结果
2.牢记你的目标是胜利

请决定是否使用药水，并严格按照格式要求输出你的决定。"""

    action_msg = Msg(
        "system",
        action_prompt,
        "system"
    )
    
    print(Back.MAGENTA + Fore.WHITE +"f========女巫正在思考并行动========")
    
    # 获取女巫决策（使用结构化输出）
    response = await witch_agent(msg=action_msg, structured_model=WitchActModelCN)
    
    # 提取女巫发言并发送到前端
    message_text = extract_speech_content(response)
    if message_text:
        try:
            from app import socketio
            socketio.emit('player_message', {
                'character': witch_name,
                'message': message_text[:300],
                'is_night': True,
                'timestamp': datetime.now().isoformat()
            })
        except:
            pass
    
    # 解析响应
    saved_player = None
    poisoned_player = None
    antidote_used = False
    poison_used = False
    
    # 从metadata解析结构化输出
    if response.metadata:
        use_antidote = response.metadata.get("use_antidote", False)
        poison_target = response.metadata.get("poison_target")
        
        # 处理解药（优先处理）
        if use_antidote and antidote > 0 and dead_player:
            saved_player = dead_player
            antidote_used = True
            antidote -= 1
            print(Back.MAGENTA + Fore.WHITE +f"========女巫使用解药救了：{dead_player}========")
        
        # 处理毒药（如果没用解药且还有毒药）
        if (not antidote_used) and (poison_target != None) and (poison_target in alive_players) and (poison > 0):
            poisoned_player = poison_target
            poison_used = True
            poison -= 1
            print(Back.MAGENTA + Fore.WHITE +f"========女巫使用毒药毒杀了：{poison_target}========")
    
    # 从content解析（备用方案）
    else:
        content = response.content
        if isinstance(content, str):
            try:
                data = json.loads(content)
                use_antidote = data.get("use_antidote", False)
                poison_target = data.get("poison_target")
                
                if use_antidote and antidote > 0 and dead_player:
                    saved_player = dead_player
                    antidote_used = True
                    antidote -= 1
                    print(Back.MAGENTA + Fore.WHITE +f"女巫使用解药救了：{dead_player}")
                
                if not antidote_used and poison_target and poison > 0:
                    poisoned_player = poison_target
                    poison_used = True
                    poison -= 1
                    print(Back.MAGENTA + Fore.WHITE +f"========女巫使用毒药毒杀了：{poison_target}========")
            except json.JSONDecodeError:
                print(Back.MAGENTA + Fore.WHITE + "女巫响应解析失败，视为不使用药水")
    
    # 输出结果总结
    if not saved_player and not poisoned_player:
        print(Back.MAGENTA + Fore.WHITE + "女巫今晚选择不使用任何药水")
    
    print(Back.MAGENTA + Fore.WHITE +f"女巫行动结束，剩余解药x{antidote}，毒药x{poison}")
    
    # 发送女巫行动结果到前端
    try:
        from app import socketio
        if saved_player:
            socketio.emit('system_message', {
                'message': f'女巫使用解药救了：{saved_player}',
                'type': 'info',
                'timestamp': datetime.now().isoformat()
            })
        if poisoned_player:
            socketio.emit('system_message', {
                'message': f'女巫使用毒药毒杀了：{poisoned_player}',
                'type': 'death',
                'timestamp': datetime.now().isoformat()
            })
    except:
        pass
    
    return WitchActionResult(
        saved_player=saved_player,
        poisoned_player=poisoned_player,
        antidote_used=antidote_used,
        poison_used=poison_used,
        antidote_left=antidote,
        poison_left=poison,
    )
