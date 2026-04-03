import asyncio
import json
import os
import logging
import random
from copy import deepcopy

from agentscope.agent import ReActAgent, UserAgent
from agentscope.memory import InMemoryMemory
from agentscope.formatter import (
    OpenAIChatFormatter,
    OpenAIMultiAgentFormatter,
    DashScopeChatFormatter
)
from agentscope.model import OpenAIChatModel
from agentscope.token import OpenAITokenCounter
from agentscope.message import (
    Msg,
    AudioBlock,
    ToolUseBlock,
    ToolResultBlock,
    ImageBlock,
    VideoBlock,
)
from agentscope.pipeline import MsgHub
from agentscope.tool import Toolkit
from dotenv import load_dotenv
from typing import List, Dict, Optional

from pydantic import BaseModel

from colorama import Fore, Back, Style, init
init()  # Windows 需要


# 加载 .env 文件中的环境变量
load_dotenv()

# 从 prompt.py 导入角色 prompt
from prompt import (
    create_prompt,
    Wolve_prompt,
    Villager_prompt,
    Witch_prompt,
    Seer_prompt
)



"""
ReActAgent，改写observe和print，在MsgHub中不把他人的思考observe进记忆，在发言时不输出思考内容和工具调用
"""
class ReActAgentNoThinking(ReActAgent):
    async def observe(self, msg: Msg | list[Msg] | None) -> None:
        # 过滤 thinking 后再加入 memory
        if isinstance(msg, Msg):
            filtered_blocks = [
                block for block in msg.get_content_blocks()
                if block.get("type") != "thinking"
            ]
            if filtered_blocks:
                msg = Msg(
                    name=msg.name,
                    content=filtered_blocks,
                    role=msg.role,
                    metadata=msg.metadata,
                )
        await self.memory.add(msg)

    
    async def print(
        self,
        msg: Msg,
        last: bool = True,
        speech: AudioBlock | list[AudioBlock] | None = None,
    ) -> None:
        """The function to display the message.

        Args:
            msg (`Msg`):
                The message object to be printed.
            last (`bool`, defaults to `True`):
                Whether this is the last one in streaming messages. For
                non-streaming message, this should always be `True`.
            speech (`AudioBlock | list[AudioBlock] | None`, optional):
                The audio content block(s) to be played along with the
                message.
        """
        if not self._disable_msg_queue:
            await self.msg_queue.put((deepcopy(msg), last, speech))
            # Yield control to the event loop, allowing consumer coroutines
            # to process messages from the queue. This prevents the producer
            # from monopolizing the event loop.
            await asyncio.sleep(0)

        if self._disable_console_output:
            return

        # The accumulated textual content to print, including the text blocks
        # and the thinking blocks
        thinking_and_text_to_print = []

        for block in msg.get_content_blocks():
            if block["type"] == "text":
                self._print_text_block(
                    msg.id,
                    name_prefix=msg.name,
                    text_content=block["text"],
                    thinking_and_text_to_print=thinking_and_text_to_print,
                )

            elif block["type"] == "thinking":
                pass

            elif last:
                # self._print_last_block(block, msg)
                pass

        # Play audio block if exists
        if isinstance(speech, list):
            for audio_block in speech:
                self._process_audio_block(msg.id, audio_block)
        elif isinstance(speech, dict):
            self._process_audio_block(msg.id, speech)

        # Clean up resources if this is the last message in streaming
        if last and msg.id in self._stream_prefix:
            if "audio" in self._stream_prefix[msg.id]:
                player, _ = self._stream_prefix[msg.id]["audio"]
                # Close the miniaudio player
                player.close()
            stream_prefix = self._stream_prefix.pop(msg.id)
            if "text" in stream_prefix and not stream_prefix["text"].endswith(
                "\n",
            ):
                print()




"""
实例化agent
"""
def create_character(character_name:str,character_prompt:str):
        # 创建模型实例
        model = OpenAIChatModel(
            model_name=os.environ["LLM_MODEL_ID"],
            api_key=os.environ["LLM_API_KEY"],
            client_kwargs={
                "base_url": os.environ["LLM_BASE_URL"],
            },
        )
        
        # 创建token计数器
        token_counter = OpenAITokenCounter(model_name=os.environ["LLM_MODEL_ID"])
        
        agent = ReActAgentNoThinking(
                    name=character_name,
                    sys_prompt=character_prompt,
                    model=model,
                    formatter=OpenAIChatFormatter(),  # 用于 user-assistant 对话的格式化器
                    memory=InMemoryMemory(),
                    toolkit=Toolkit(),
                    max_iters=1,
                    compression_config=ReActAgent.CompressionConfig(
                        enable=True,
                        agent_token_counter=token_counter,  # 使用创建的token计数器
                        trigger_threshold=6000,  # token阈值
                        keep_recent=10,  # 保留最近10条不压缩
                    )
                )
        
        # 关闭控制台输出，避免打印 tool_use/tool_result

        return agent






class Player:
    def __init__(self, character: str, agent: ReActAgent, 
                 role: str, is_alive: bool = True):
        self.character = character    # 三国角色
        self.agent = agent            # AI Agent
        self.role = role              # 狼人杀身份（狼人/平民/预言家/女巫）
        self.is_alive = is_alive      # 是否存活
        self.vote_count = 0           # 当前轮次被投票数





class GameState:
    """游戏状态管理"""
    def __init__(self):
        self.players: List[Player] = []
        self.day = 0                  # 第几天
        self.phase = "night"          # night/day
        self.dead_players: List[Player] = []
        self.votes: Dict[str, str] = {}  # 投票记录 {投票者: 被投者}
        self.seer: List[Player] = []  # 预言家玩家
        self.witch: List[Player] = []  # 女巫玩家
        self.wolves: List[Player] = []  # 狼人玩家列表
        self.villagers: List[Player] = []  # 平民玩家列表
        self.witch_antidote: int = 1  # 女巫药水数量
        self.witch_poison: int = 1  # 女巫毒药数量


    







from game_night import werewolf_phase,seer_phase,witch_phase
from game_day import discuss_phase, vote_phase



class WerewolfGame:
    """狼人杀游戏主控"""
    
    def __init__(self, player_configs: List[Dict], discussion_rounds: int = 3):
        """
        player_configs: [
            {"character": "刘备", "prompt": Liubei_prompt},
            {"character": "曹操", "prompt": Caocao_prompt},
            ...
        ]
        discussion_rounds: 白天讨论轮数
        """
        self.state = GameState()
        self.player_configs = player_configs
        self.discussion_rounds = discussion_rounds
        self.event_handler = None  # 事件处理器，用于UI通信
        
    # ========== 初始化函数 ==========
    
    def assign_roles(self) -> Dict[str, str]:
        """随机分配角色
        
        角色配置规则：
        - 5人：2狼 + 2平民 + 1预言家 + 0女巫
        - 6人：2狼 + 3平民 + 1预言家 + 0女巫
        - 7人：2狼 + 4平民 + 1预言家 + 0女巫
        - 8人：3狼 + 4平民 + 1预言家 + 0女巫
        - 9人：3狼 + 5平民 + 1预言家 + 0女巫
        - 10人：3狼 + 5平民 + 1预言家 + 1女巫
        """
        num_players = len(self.player_configs)
        
        if num_players < 5 or num_players > 11:
            raise ValueError(f"玩家人数必须在5-11人之间，当前{num_players}人")
        
        # 角色配置表 (狼人, 平民, 预言家, 女巫)
        role_config = {
            5: (1, 3, 1, 0),
            6: (2, 3, 1, 0),
            7: (2, 4, 1, 0),
            8: (3, 4, 1, 0),
            9: (3, 5, 1, 0),
            10: (3, 5, 1, 1),
            11: (3, 6, 1, 1),
        }
        
        num_wolves, num_villagers, num_seer, num_witch = role_config[num_players]
        
        # 构建角色池
        roles = []
        roles.extend(["狼人"] * num_wolves)
        roles.extend(["平民"] * num_villagers)
        if num_seer > 0:
            roles.append("预言家")
        if num_witch > 0:
            roles.append("女巫")
        
        # 随机打乱
        import random
        random.shuffle(roles)
        
        # 分配给玩家
        role_assignment = {}
        for i, config in enumerate(self.player_configs):
            character = config["character"]
            role_assignment[character] = roles[i]
        
        peizhi = f"{num_wolves}狼{num_villagers}平民{num_seer}预言家{num_witch}女巫"
        
        return role_assignment ,peizhi
    
    def create_agents(self) -> None:
        """为每个玩家创建Agent并更新state"""
        
        # 角色提示词映射
        role_prompt_map = {
            "狼人": Wolve_prompt,
            "平民": Villager_prompt,
            "预言家": Seer_prompt,
            "女巫": Witch_prompt,
        }
        
        # 先分配角色
        role_assignment,peizhi = self.assign_roles()
        
        # 获取狼人列表（用于给狼人提示词）
        wolves = [name for name, role in role_assignment.items() if role == "狼人"]
        
        # 获取所有玩家名称列表
        all_players = [config["character"] for config in self.player_configs]
        
        # 为每个玩家创建Agent
        for config in self.player_configs:
            character = config["character"]
            character_prompt = config["prompt"]
            role = role_assignment[character]
            
            # 获取对应角色的提示词
            role_prompt = role_prompt_map[role]
            
            # 生成完整prompt
            full_prompt = create_prompt(
                character=character,
                character_prompt=character_prompt,
                role=role,
                role_prompt=role_prompt,
                wolves=wolves,
                peizhi=peizhi,
                all_players=all_players
            )
            
            # 创建Agent
            agent = create_character(character, full_prompt)
            
            # 创建Player对象并加入state
            player = Player(
                character=character,
                agent=agent,
                role=role,
                is_alive=True
            )
            self.state.players.append(player)
            
            # 根据角色分类
            if role == "狼人":
                self.state.wolves.append(player)
            elif role == "预言家":
                self.state.seer.append(player)
            elif role == "女巫":
                self.state.witch.append(player)
            elif role == "平民":
                self.state.villagers.append(player)

        # 游戏初始化时随机一次发言/行动顺序，后续轮次沿用该顺序
        random.shuffle(self.state.players)
        print(Style.BRIGHT + Fore.CYAN + "本局白天发言顺序（初始化随机）：")
        print(Style.BRIGHT + Fore.CYAN + f"  {' -> '.join([p.character for p in self.state.players])}")
        
        print(Style.BRIGHT + Fore.BLUE +f"游戏初始化完成，共{len(self.state.players)}人：")
        print(Style.BRIGHT + Fore.RED + f"  狼人({len(self.state.wolves)}人): {[p.character for p in self.state.wolves]}")
        print(Style.BRIGHT + Fore.WHITE + f"  平民({len(self.state.villagers)}人): {[p.character for p in self.state.villagers]}")
        print(Style.BRIGHT + Fore.YELLOW + f"  预言家({len(self.state.seer)}人): {[p.character for p in self.state.seer]}")
        print(Style.BRIGHT + Fore.MAGENTA + f"  女巫({len(self.state.witch)}人): {[p.character for p in self.state.witch]}")
        print("\n")
    # ========== 游戏流程控制 ==========
    
    async def run_game(self) -> str:
        print("\n")
        print(Back.WHITE + Fore.BLACK +"!!!!!!!!!游戏开始!!!!!!!!!!")
        print("\n")
        
        self._emit_system_message('游戏开始！', 'info')
        
        """运行完整游戏，返回胜利方"""
        while not self.check_game_end():
            result = await self.night_phase()   # 夜晚阶段
            if self.check_game_end():
                break
            await self.day_phase(result)     # 白天阶段
        
        winner = self.get_winner()
        self._emit_game_end(winner)
        return winner
    
    async def night_phase(self) -> None:
        """夜晚阶段"""
        self.state.day += 1
        self.state.phase = "night"
        
        print("\n")
        print(Back.WHITE + Fore.BLACK +"========夜晚开始========")
        print("\n")
        
        self._emit_phase_change('night', self.state.day)
        self._emit_system_message(f'第{self.state.day}天夜晚开始', 'info')
        
        # 1. 狼人讨论并选择刀人目标
        dead_player = await self.wolves_discuss()
        # 2. 预言家查验
        await self.seer_check()
        # 3. 女巫救人/毒人
        if self.state.witch:
            await self.witch_action(dead_player)
        # 4. 结算死亡
        result = self.resolve_deaths(dead_player)

        return result
    
    async def day_phase(self,dead_player: Optional[str] = None) -> None:
        """白天阶段"""
        self.state.phase = "day"
        
        print("\n")
        print(Back.WHITE + Fore.BLACK +"========白天开始========")
        print("\n")
        
        self._emit_phase_change('day', self.state.day)
        self._emit_system_message(f'第{self.state.day}天白天开始', 'info')

        # 2. 玩家轮流发言
        await self.discussion_phase(dead_player)
        # 3. 投票
        await self.voting_phase()
        # 4. 公布结果并淘汰
        # self.execute_voted_player()
    
    # ========== 各角色行动 ==========
    
    async def wolves_discuss(self) -> Optional[str]:
        """狼人夜间讨论并选择目标
        
        Returns:
            被击杀的玩家姓名，如果平安夜则返回 None
        """

        """获取存活玩家"""
        alive_players = self.get_alive_players()
        alive_names = [p.character for p in alive_players]
        


        """获取狼人"""
        wolves = [p.agent for p in self.get_wolves() if p.is_alive]



        """调用狼人阶段,返回击杀对象和存活玩家"""
        kill_target, remaining_alive = await werewolf_phase(
            wolves,
            alive_names,
            3
        )
        


        """后处理"""
        if kill_target:
            # 找到被杀的玩家并标记死亡
            for player in self.state.players:
                if player.character == kill_target and player.is_alive:
                    player.is_alive = False
                    self.state.dead_players.append(player)
                    print(Back.RED + Fore.WHITE +f"【夜晚】{kill_target} 被狼人击杀！")
                    break
            return kill_target
        else:
            print(Back.WHITE + Fore.BLACK +f"【夜晚】平安夜，无人死亡")
            return None   







    async def seer_check(self) -> None:
        """预言家查验身份"""
        print(Back.YELLOW + Fore.WHITE +"........预言家开始行动........")

        """获取预言家"""
        seers = [(p.agent,p.character) for p in self.state.seer if p.is_alive]


        all_players = [p.character for p in self.state.players]
        
        """调用预言家验人阶段"""
        check_target = await seer_phase(seers,all_players)

        """获取狼人名单"""
        wolves = [p.character for p in self.get_wolves()]
        wolves_str = ", ".join(wolves)

        if check_target in wolves:
            print(Back.YELLOW + Fore.WHITE +f"........预言家验证{check_target} 是狼人........")
            result = Msg(
                "system",
                f"{check_target} 是狼人",
                "system"
            )
            for seer_agent,name in seers:
                await seer_agent.observe(result)
            
            # 发送验人结果到前端（上帝模式）
            self._emit_system_message(f'预言家查验结果：{check_target} 是狼人', 'info')

        else:
            print(Back.YELLOW + Fore.WHITE +f"........预言家验证{check_target} 是好人........")
            result = Msg(
                "system",
                f"{check_target} 是好人",
                "system"
            )
            for seer_agent,name in seers:
                await seer_agent.observe(result)
            
            # 发送验人结果到前端（上帝模式）
            self._emit_system_message(f'预言家查验结果：{check_target} 是好人', 'info')
        
        
    
    async def witch_action(self,dead_player: Optional[str] = None) -> None:
        """女巫行动"""

        """获取女巫"""
        witchs = [(p.agent,p.character) for p in self.state.witch if p.is_alive]


        """获取存活玩家"""
        alive_players = self.get_alive_players()
        alive_names = [p.character for p in alive_players]


        """调用女巫行动阶段"""
        result = await witch_phase(witchs, alive_names,self.state.witch_antidote,self.state.witch_poison,dead_player)
        
        """后处理：更新游戏状态"""
        saved_player = result.saved_player
        poisoned_player = result.poisoned_player
        
        # 更新女巫药水状态
        self.state.witch_antidote = result.antidote_left
        self.state.witch_poison = result.poison_left
        
        # 处理被救的玩家（从死亡列表中移除）
        if saved_player and dead_player and saved_player == dead_player:
            print(Back.MAGENTA + Fore.WHITE +f"【女巫】{saved_player} 被解药救活")
            # 将被救的玩家从死亡列表中移除
            for player in self.state.dead_players[:]:
                if player.character == saved_player:
                    self.state.dead_players.remove(player)
                    player.is_alive = True
                    break
        
        # 处理被毒的玩家（添加到死亡列表）
        if poisoned_player:
            # 检查目标是否存活
            if poisoned_player in alive_names:
                print(Back.MAGENTA + Fore.WHITE +f"【女巫】{poisoned_player} 被毒药毒杀")
                # 找到对应玩家并标记为死亡
                for player in self.state.players:
                    if player.character == poisoned_player and player.is_alive:
                        player.is_alive = False
                        self.state.dead_players.append(player)
                        break
            else:
                print(Back.MAGENTA + Fore.WHITE +f"【女巫】毒药目标 {poisoned_player} 已经死亡或不存在")
        
        print(Back.MAGENTA + Fore.WHITE +f"【女巫阶段结束】剩余解药x{self.state.witch_antidote}，毒药x{self.state.witch_poison}")
    




    # ========== 发言与投票 ==========
    
    async def discussion_phase(self,dead_player: Optional[str] = None) -> None:
        """白天讨论阶段"""
        # 存活玩家按顺序发言

        """获取存活玩家"""
        alive_players = self.get_alive_players()
        alive_players = [(p.agent,p.character) for p in alive_players]

        """调用讨论阶段"""
        await discuss_phase(alive_players, dead_player, self.discussion_rounds)



    
    async def voting_phase(self) -> None:
        """投票阶段"""
        # 每个存活玩家投票
        """获取存活玩家"""
        alive_players = self.get_alive_players()
        alive_players = [p.agent for p in alive_players]

        """调用投票阶段"""
        out_player,alive_players = await vote_phase(alive_players)
    
        if out_player:
            # 找到被杀的玩家并标记死亡
            for player in self.state.players:
                if player.character == out_player and player.is_alive:
                    player.is_alive = False
                    self.state.dead_players.append(player)
                    print(Back.WHITE + Fore.BLACK +f"【白天】{out_player} 被投票淘汰！")

                    # 发送死亡消息到前端
                    self._emit_system_message(f'{out_player} 被投票淘汰！', 'death')
                    self._emit_player_death(out_player, '被投票淘汰')

                    msg = Msg(
                        "system",
                        f"{out_player} 被投票淘汰！",
                        "system"
                    )
                    await self.broadcast(msg)

                    break
            return out_player
        else:
            print(Back.WHITE + Fore.BLACK +f"【白天】投票结束，无人死亡")
            self._emit_system_message('投票结束，无人死亡', 'info')
            msg = Msg(
                "system",
                "投票结束，无人死亡",
                "system"
            )
            await self.broadcast(msg)
            return None   













    # ========== 工具函数 ==========
    
    async def broadcast(self, msg: Msg, exclude: Player = None) -> None:
        """广播消息给所有玩家（除了exclude）"""
        tasks = []
        for player in self.state.players:
            if player != exclude and player.is_alive:
                tasks.append(player.agent.observe(msg))
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
    
    def check_game_end(self) -> bool:
        """检查游戏是否结束"""
        wolves = [p.character for p in self.get_wolves() if p.is_alive]

        # print(wolves)
        good = [p.character for p in self.get_good_players() if p.is_alive]
        # 狼人全死 或 好人全死 或 狼人数量>=好人数量
        return len(wolves) == 0 or len(good) == 0 or len(wolves) >= len(good)
    
    def get_winner(self) -> str:
        """获取胜利方"""
        alive_wolves = [p for p in self.get_wolves() if p.is_alive]
        alive_good = [p for p in self.get_good_players() if p.is_alive]
        
        # 狼人全死，好人胜利
        if len(alive_wolves) == 0:
            return "好人"
        # 好人全死，狼人胜利
        if len(alive_good) == 0:
            return "狼人"
        # 狼人数量 >= 好人数量，狼人胜利
        if len(alive_wolves) >= len(alive_good):
            return "狼人"
        # 默认情况（不应该发生）
        return "狼人"

    def get_alive_players(self) -> List[Player]:
        """获取所有存活玩家"""
        aliv_list = [player for player in self.state.players if player.is_alive]
        return aliv_list

    def get_good_players(self) -> List[Player]:
        """获取所有好人玩家"""
        good_list = [player for player in self.state.players if player.role != "狼人"]
        return good_list
    
    def get_wolves(self) -> List[Player]:
        """获取所有狼人玩家"""
        wolf_list = [player for player in self.state.players if player.role == "狼人"]
        return wolf_list


    def resolve_deaths(self,dead_player:str)->str:
        """判断夜晚是否有人最终死亡"""
        # 检查是否有人被狼人刀
        for player in self.state.players:
            if player.character == dead_player:
                if player.is_alive:
                    print(Back.WHITE + Fore.BLACK +f"【夜晚】平安夜")
                    self._emit_event('on_system_message', '平安夜', 'info')
                    return "平安夜"
                else:
                    print(Back.WHITE + Fore.BLACK +f"【夜晚】{dead_player} 被狼人杀害")
                    # 发送死亡阶段动画
                    self._emit_event('on_phase_change', 'death', self.state.day)
                    self._emit_event('on_player_death', dead_player, '被狼人杀害')
                    return dead_player
        return None

    # ========== 事件辅助方法 ==========
    
    def _emit_event(self, event_name, *args, **kwargs):
        """触发事件，如果有事件处理器的话"""
        if self.event_handler and hasattr(self.event_handler, event_name):
            try:
                getattr(self.event_handler, event_name)(*args, **kwargs)
            except Exception as e:
                print(f"Event emission error: {e}")

    def _emit_phase_change(self, phase, day):
        """触发阶段变更事件"""
        self._emit_event('on_phase_change', phase, day)

    def _emit_player_message(self, character, message, is_night=False):
        """触发玩家发言事件"""
        self._emit_event('on_player_speak', character, message, is_night)

    def _emit_system_message(self, message, msg_type='info'):
        """触发系统消息事件"""
        self._emit_event('on_system_message', message, msg_type)

    def _emit_player_death(self, character, reason):
        """触发玩家死亡事件"""
        self._emit_event('on_player_death', character, reason)

    def _emit_vote_result(self, votes, eliminated):
        """触发投票结果事件"""
        self._emit_event('on_vote_result', votes, eliminated)

    def _emit_game_end(self, winner):
        """触发游戏结束事件"""
        self._emit_event('on_game_end', winner)



