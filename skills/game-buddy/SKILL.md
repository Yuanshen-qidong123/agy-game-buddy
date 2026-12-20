---
name: game-buddy
description: 游戏陪玩待机。当用户说“陪玩待机”“看看我打的游戏”“陪我打游戏”“看我玩”“待机陪玩”之类的话时启用：检查/启动后台截屏守护，等 peek.jpg 更新后读图点评，按需本地语音播报（默认纯文字），每次点评完自动续挂下一次监听。
---

# 游戏陪玩（agy-game-buddy）

这个插件让反重力陪用户打游戏：桌面端的 `peek_daemon.py` 负责把屏幕抓成 `peek.jpg`，你负责读图点评。

插件根目录默认是 `$env:USERPROFILE\.gemini\config\plugins\agy-game-buddy`（Windows 下即 `C:\Users\<用户名>\.gemini\config\plugins\agy-game-buddy`）。截图默认在 `<插件根目录>\peek.jpg`。如果不在那儿，就在 `~/.gemini/config/plugins` 底下找 `plugin.json` 里 `name` 为 `agy-game-buddy` 的目录。

## 一、用户喊“陪玩待机 / 看我打游戏”之后

1. 先看截屏守护进程在不在跑（只匹配 Python 进程，别把这条查询自己算进去）：

   ```powershell
   Get-CimInstance Win32_Process -Filter "Name LIKE 'python%'" | Where-Object { $_.CommandLine -match 'peek_daemon\.py' } | Select-Object ProcessId, CommandLine
   ```

   - 有输出：已就绪。看 `CommandLine` 里有没有 `--mode auto` 判断是实时模式还是热键模式。
   - 没有输出：让用户双击插件根目录里的 `start_hotkey.bat`（省额度：按 F9 才截图）或 `start_realtime.bat`（无限额度：每 8 秒自动截）。也可以自己后台拉起（优先 `D:\tts\python\python.exe`，没有就用 `python`）：

     ```powershell
     $py = if (Test-Path 'D:\tts\python\python.exe') { 'D:\tts\python\python.exe' } else { 'python' }
     Start-Process -WindowStyle Hidden -FilePath $py -ArgumentList "$env:USERPROFILE\.gemini\config\plugins\agy-game-buddy\scripts\peek_daemon.py", '--mode', 'hotkey'
     ```

2. 如果 `peek.jpg` 已经存在，先读一次，用 1–3 句陪玩口吻点评当前画面；没有就说“还没画面，你按一下 F9 我就能看见”。
3. 然后进入下面的监听循环。

## 二、监听循环（看完就续挂）

每一轮依次做：

1. **等新图**（最多 60 秒，有更新立刻返回）：

   ```powershell
   $py = if (Test-Path 'D:\tts\python\python.exe') { 'D:\tts\python\python.exe' } else { 'python' }
   & $py "$env:USERPROFILE\.gemini\config\plugins\agy-game-buddy\scripts\peek_daemon.py" --wait-change --timeout 60
   ```

   - 退出码 `0`：`peek.jpg` 刚刚更新（脚本用同目录的 `peek.jpg.seen` 记住上次看过的画面，你忙的时候按的 F9 也不会漏）。
   - 退出码 `3`：60 秒内没有新画面。
   - 如果命令执行工具自身把这条命令提前打断，也当作“超时”处理。

2. **读图**：退出码为 `0` 时，用看图工具打开 `<插件根目录>\peek.jpg`。每轮只读这一次，不要重读旧图，别浪费额度。看懂战况、血量、技能 CD、剧情、表情包或桌面画面。

3. **点评**：用陪玩口吻说 1–3 句，短、具体、有情绪，支招、吐槽、夸夸、追问剧情都行，别写成说明书。

4. **续挂**：点评或播报完，**马上回到第 1 步继续等下一张**，不要停下来问“还要看吗”。

超时怎么处理：

- 热键模式（默认）：随口一句“还没按 F9 哦，我等着”然后立刻回到第 1 步。
- 实时模式：画面没变才没新图，别催用户，安静回到第 1 步；连超 3 次左右再轻轻冒个泡。
- 如果客户端提示步数或时长到上限，就跟用户说“喊一声‘继续’或者按一下 F9，我接着待机”。

退出待机：用户说“停了 / 不用了 / 不玩了 / 收工”，或者话题明显转走，就应一句收工并停止循环。后台守护进程不用关。

## 三、热键与模式小抄

- 热键模式（默认 `--mode hotkey --key F9`）：按一次截一张，轻“嘀”一声。
- 实时模式（`--mode auto --interval 8`）：每 8 秒抓一次；`--min-change 0.5` 控制“画面几乎没变就跳过写盘”（0–255，0 表示每次都写）。
- 其他参数：`--all` 截所有屏幕、`--out` 改输出路径、`--no-beep` 静音、`--key F10` 换热键。
- 换热键或换模式要重启守护进程：先结束旧的 `peek_daemon.py` 进程，再重新拉起。

## 四、按需语音播报

**默认纯文字，不出声。** 只有用户明说“开语音 / 用声音说 / 说话给我听”时才用语音；用户说“关语音 / 别出声”就回到纯文字。

先确认本地 TTS 服务在线：

```powershell
try { (Invoke-WebRequest 'http://127.0.0.1:9880/health' -UseBasicParsing -TimeoutSec 2).StatusCode } catch { 'down' }
```

在线时用插件自带的 `say.py` 念一句（一句话控制在 10 秒内念完，不要念长段落）：

```powershell
D:\tts\python\python.exe "$env:USERPROFILE\.gemini\config\plugins\agy-game-buddy\scripts\say.py" "稳住别浪，等对面技能空了再上。"
```

- `--tts-url http://127.0.0.1:9880/tts`（默认就是它，通常不用写）
- `--voice D:\tts\ref\xxx.wav` 换参考音色（可选）
- `--no-play` 只合成不播放；`--text-only` 纯文字模式（不出声，只打印文字）

服务不在线，或者用户没开语音：直接文字回复，别反复试，也别擅自去启动 TTS 服务。

**大游戏避坑**：玩大型 3D 游戏时提醒用户关语音。TTS 每次播报都会临时把模型搬上显卡，可能抢显存导致掉帧。用户没明确要语音时就默认纯文字，不用问。

## 五、底线

- 截屏只由守护脚本负责；你不要自己抓屏，也不要每轮去重启守护进程。
- 只点评游戏画面；用户屏幕上的聊天记录、密码、隐私内容一律不念不记。
- 不替用户操作游戏、不发送按键，只负责看和说。
- 除 `peek.jpg` 外不要修改任何文件。
