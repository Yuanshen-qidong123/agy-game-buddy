# agy-game-buddy · 反重力游戏陪玩插件

让 Google Antigravity（反重力）坐在旁边看你打游戏：你按一下 F9，它就自动读图点评、支招、吐槽；也能开实时模式每几秒自动看。可选本地 TTS 语音播报，默认纯文字。只要 Python + Pillow，没有别的依赖。

## 一、安装（三步）

1. 把整个 `agy-game-buddy` 文件夹复制到 `~/.gemini/config/plugins/agy-game-buddy/`，Windows 下就是：

   ```
   C:\Users\<你的用户名>\.gemini\config\plugins\agy-game-buddy\
   ```

   复制完目录里应该能看到 `plugin.json`、`scripts\`、`skills\`、`start_hotkey.bat` 这些文件。

2. 确认有 Python 和 Pillow。启动脚本会优先用 `D:\tts\python\python.exe`（如果你有的话），没有就用系统的 `python`。缺少 Pillow 时运行一下：

   ```powershell
   python -m pip install pillow
   ```

3. 双击 `start_hotkey.bat` 或 `start_realtime.bat`，然后打开反重力，在聊天里喊一句：

   > 陪玩待机

   技能会自动加载，开玩。

## 二、两种模式

| 模式 | 怎么启动 | 适合谁 | 说明 |
|---|---|---|---|
| 热键模式（默认） | 双击 `start_hotkey.bat` | 滚动额度用户 | 按一次 **F9** 才截一张图，轻“嘀”一声 |
| 实时模式 | 双击 `start_realtime.bat` | 无限额度 / 本地视觉模型 | 每 8 秒自动截一次，画面几乎没变时跳过写盘 |

黑框里的守护进程一开就一直盯着：热键模式下你按 F9 它才抓屏，`peek.jpg` 默认存在插件根目录（`peek.jpg`）。然后你回到聊天里说“陪玩待机”或“看我打游戏”，AI 就开始看这张图，点评完会自己接着等下一张，不用你再说一遍。

## 三、关掉

- 聊天里说“停了 / 不玩了 / 收工”就退出待机。
- 截屏守护在单独的黑色窗口里，关窗口或 Ctrl+C 就退出。

## 四、语音播报（可选）

默认不出声，纯文字。想听 AI 说话，前提是本地跑着一个 TTS 服务（默认 `http://127.0.0.1:9880/tts`）。插件自带 `scripts\say.py`：

```powershell
python scripts\say.py "稳住别浪，等对面技能空了再上。"
```

- 换服务地址：`--tts-url http://127.0.0.1:9880/tts`
- 换音色：`--voice D:\tts\ref\voice_cat_lively.wav`
- 只合成不播放：`--no-play`
- 纯文字模式（不调用 TTS）：`--text-only`

想在聊天里让 AI 开语音，就说“开语音”；说“关语音”切回文字。

> **大游戏避坑提示**：玩大型 3D 游戏时建议关语音。TTS 每次播报都会临时把模型搬上显卡，容易抢显存、导致掉帧卡顿。纯文字模式完全没这个问题。

## 五、参数速查

### scripts\peek_daemon.py

| 参数 | 默认 | 说明 |
|---|---|---|
| `--mode hotkey\|auto` | `hotkey` | 热键模式 / 实时模式 |
| `--key F9` | `F9` | 热键模式按键；支持 F1–F24、PRINTSCREEN、PAUSE、HOME、END、INSERT、DELETE、PAGEUP、PAGEDOWN、SCROLLLOCK、`0x` 虚拟键码 |
| `--interval 8` | `8` | 实时模式抓屏间隔（秒） |
| `--min-change 0.5` | `0.5` | 实时模式画面差异阈值（0–255），低于它就跳过写盘；`0` 表示每次都写 |
| `--all` | 关 | 截取所有屏幕（默认只截主屏） |
| `--out PATH` | `<插件目录>\peek.jpg` | 输出路径 |
| `--no-beep` | 关 | 热键模式截图成功时不响 |
| `--wait-change` | 关 | 不截屏，等 `peek.jpg` 更新后退出（给 AI 续挂监听用；同目录会写一个 `peek.jpg.seen` 记住已看过的画面） |
| `--timeout 60` | `60` | `--wait-change` 的等待秒数 |

### scripts\say.py

| 参数 | 默认 | 说明 |
|---|---|---|
| `--tts-url URL` | `http://127.0.0.1:9880/tts` | 本地 TTS 服务地址 |
| `--voice PATH` | 服务默认 | 参考音色 WAV |
| `--out PATH` | 不保存 | 另存一份 WAV |
| `--no-play` | 关 | 只合成不播放 |
| `--text-only` | 关 | 纯文字模式，不调用 TTS |

## 六、常见问题

- **按 F9 没反应？** 确认 `start_hotkey.bat` 的黑框还开着。热键走的是系统级按键状态检测（`GetAsyncKeyState`），游戏抢键盘也不影响。
- **截出来一片黑？** 有些游戏的“独占全屏”模式不让截屏，把游戏改成“无边框窗口”就好。
- **提示找不到 Python？** 装 Python 3，安装时勾选 `Add python.exe to PATH`；或者把 Python 装到 `D:\tts\python\python.exe`。
- **AI 看一会就不看了？** 看它是不是提示步数到上限了，喊一声“继续”或按一下 F9 就续上了。

## 七、文件结构

```
agy-game-buddy/
├── plugin.json
├── README.md
├── start_hotkey.bat
├── start_realtime.bat
├── skills/
│   └── game-buddy/
│       └── SKILL.md
└── scripts/
    ├── peek_daemon.py
    └── say.py
```

## 八、许可

MIT
