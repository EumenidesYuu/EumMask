# ChatMask · 微信群聊遮罩

Windows 桌面小工具。在群聊里选定一位成员，用本地视觉匹配识别其消息区域，再通过独立窗口覆盖画面。适合希望减少群聊干扰、又需要保留完整聊天记录的场景。

**公开版仅改变本机显示。** 不会删除或撤回消息，也不会替你修改微信设置。切换窗口、滚动、截图失败或匹配不准时，原文可能短暂出现。不要依赖它隐藏机密信息。

## 开始使用

面向 Windows 10/11 和桌面微信。建议使用带 Tk 的 64 位 Python 3.12。控件布局和显示缩放的变化可能影响识别。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

1. 打开目标群，确保对方完整的头像和昵称可见。点击「重新校准」。
2. 按提示依次框选群名、整个消息区、目标头像、昵称。群名不含人数，昵称不要框入正文。按 Esc 可取消。
3. 点击「启用并收起」。通过系统托盘恢复面板或暂停。窗口尺寸、DPI、群名、头像或主题变化时重新校准。

## 实现

| 模块 | 作用 |
| --- | --- |
| [main.py](main.py) | Tk 控制面板、任务队列和托盘 |
| [wechat.py](wechat.py) | 窗口定位与画面获取 |
| [detector.py](detector.py) | NumPy 头像和昵称模板匹配 |
| [visual_mode.py](visual_mode.py) | 群名校验、背景采样与消息区域估计 |
| [overlay.py](overlay.py) | Win32 遮罩与窗口位置同步 |

校准结果保存在程序旁边的 **rule.npz**，可能含群名、头像和昵称图块。请勿上传或分享。退出程序后删除该文件可清除规则。程序不会主动联网传输聊天画面。

## 测试

```powershell
.\.venv\Scripts\python.exe -m unittest test_detect
```

检测单元测试使用合成画面，不需要登录微信。实际匹配效果受字体、气泡样式和客户端版本影响。本项目为独立工具，与微信官方无关联。
