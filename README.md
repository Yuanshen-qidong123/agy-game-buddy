# agy-game-buddy · 反重力游戏陪玩插件

让 Google Antigravity（反重力）坐在旁边看你打游戏：你按一下 F9，它就自动读图点评、支招、吐槽；也能开实时模式每几秒自动看。带一个本地可视化控制台，点鼠标就能切换模式、开关语音、看最新画面。只要 Python + Pillow，没有别的依赖。

## 一、安装（三步）

1. 把整个 `agy-game-buddy` 文件夹复制到 `~/.gemini/config/plugins/agy-game-buddy/`，Windows 下就是：

   ```
   C:\Users\<你的用户名>\.gemini\config\plugins\agy-game-buddy\
   ```

   复制完目录里应该能看到 `plugin.json`、`start_console.bat`、`scripts\`、`skills\` 这些文件。

2. 确认有 Python 和 Pillow。启动脚本会优先用 `D:\tts\python\python.exe`（如果你有的话），没有就用系统的 `python`。缺少 Pillow 时运行一下：

   ```powershell
   python -m pip install pillow
   ```

3. 双击 **`start_console.bat`**，浏览器会自动打开本地控制台（`http://127.0.0.1:9890`）。在页面里点“启动”，再打开反重力，在聊天里喊一句：

   > 陪玩待机

   技能会自动加载，开玩。

## 二、可视化控制台（推荐用法）

双击 `start_console.bat` 后会自动弹出浏览器，页面里能做的事：

- **启动 / 停止**截屏守护进程，实时显示运行状态和最后截屏时间；
- 一键切换 **F9 省额度模式 / 定时实时模式**，选热键、拖动间隔滑块（3–30 秒）、开关多屏；
- 开关**本地语音**并填写 TTS 地址；
- **“立即截一帧测试”** 和 **“试听语音测试”** 两个按钮；
- 右侧每 2 秒自动刷新最新 `peek.jpg` 预览，下面还能展开运行日志。

页面里的所有设置会存进插件根目录的 `config.json`（自动生成、已加入 `.gitignore`），反重力陪玩时会读它来决定用不用语音：

| 字段 | 默认 | 说明 |
|---|---|---|
| `mode` | `"hotkey"` | `hotkey` 省额度 / `auto` 定时实时 |
| `hotkey` | `"F9"` | 可选 `F8` / `F9` / `F10` / `F12` |
| `interval_sec` | `8` | 定时模式间隔，3–30 秒 |
| `all_screens` | `false` | 只截主屏 / 截所有屏幕 |
| `tts_enabled` | `false` | 纯文字 / 本地语音播报 |
| `tts_url` | `"http://127.0.0.1:9880/tts"` | 本地 TTS 服务地址 |

在控制台里切换模式时，如果守护正在运行会自动重启生效。**关掉控制台窗口（或按 Ctrl+C）会一并停掉截屏守护。**

## 三、不打开控制台也能用（备选）

| 方式 | 怎么启动 | 适合谁 |
|---|---|---|
| 热键模式 | 双击 `start_hotkey.bat` | 滚动额度用户：按一次 **F9** 才截一张图，轻“嘀”一声 |
| 实时模式 | 双击 `start_realtime.bat` | 无限额度 / 本地视觉模型：每 8 秒自动截一次，画面几乎没变时跳过写盘 |

黑框里的守护进程一开就一直盯着，`peek.jpg` 默认存在插件根目录。然后回到聊天里说“陪玩待机”或“看我打游戏”，AI 就开始看这张图，点评完会自己接着等下一张，不用你再说一遍。

## 四、语音播报（可选）

默认不出声，纯文字。在控制台把“启用本地语音”打开后，陪玩时 AI 会读 `config.json` 的 `tts_enabled`，用本地 TTS 念一句点评；前提是本机跑着 TTS 服务（默认 `http://127.0.0.1:9880/tts`）。插件自带 `scripts\say.py`，也可以手动用：

```powershell
python scripts\say.py "稳住别浪，等对面技能空了再上。"
python scripts\say.py "稳住别浪" --tts-url http://127.0.0.1:9880/tts
```

- 换音色：`--voice D:\tts\ref\voice_cat_lively.wav`
- 只合成不播放：`--no-play`
- 纯文字模式（不调用 TTS）：`--text-only`

在聊天里说“开语音 / 关语音”也能临时切换这一轮，想改默认就去控制台拨开关。

> **大游戏避坑提示**：玩大型 3D 游戏时建议关语音。TTS 每次播报都会临时把模型搬上显卡，容易抢显存、导致掉帧卡顿。控制台里一键关掉就行，纯文字模式完全没这个问题。

## 五、参数速查

### scripts\console_server.py

| 参数 | 默认 | 说明 |
|---|---|---|
| `--port` | `9890` | 控制台监听端口（固定只监听 127.0.0.1） |
| `--no-browser` | 关 | 启动时不自动打开浏览器 |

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
| `--once` | 关 | 只抓一帧保存后退出（控制台“立即截一帧测试”用） |

### scripts\say.py

| 参数 | 默认 | 说明 |
|---|---|---|
| `--tts-url URL` | `http://127.0.0.1:9880/tts` | 本地 TTS 服务地址 |
| `--voice PATH` | 服务默认 | 参考音色 WAV |
| `--out PATH` | 不保存 | 另存一份 WAV |
| `--no-play` | 关 | 只合成不播放 |
| `--text-only` | 关 | 纯文字模式，不调用 TTS |

## 六、常见问题

- **控制台打不开？** 确认 `start_console.bat` 的黑框还开着，浏览器地址是 `http://127.0.0.1:9890`。端口被占就换一个：`python scripts\console_server.py --port 9891`。
- **按 F9 没反应？** 先在控制台点“启动”，确认状态是“运行中”。热键走的是系统级按键状态检测（`GetAsyncKeyState`），游戏抢键盘也不影响。
- **截出来一片黑？** 有些游戏的“独占全屏”模式不让截屏，把游戏改成“无边框窗口”就好。
- **提示找不到 Python？** 装 Python 3，安装时勾选 `Add python.exe to PATH`；或者把 Python 装到 `D:\tts\python\python.exe`。
- **AI 看一会就不看了？** 看它是不是提示步数到上限了，喊一声“继续”或按一下 F9 就续上了。

## 七、文件结构

```
agy-game-buddy/
├── plugin.json
├── README.md
├── start_console.bat
├── start_hotkey.bat
├── start_realtime.bat
├── skills/
│   └── game-buddy/
│       └── SKILL.md
└── scripts/
    ├── console_server.py
    ├── peek_daemon.py
    └── say.py
```

运行后自动生成（已忽略，不提交）：`config.json`、`peek.jpg`、`peek.jpg.seen`、`daemon.log`、`daemon.pid`、`outputs/`。

## 八、许可

MIT
