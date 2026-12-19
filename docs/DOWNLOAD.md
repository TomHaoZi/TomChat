# 下载 TomChat

macOS 和 Windows 都可以直接下载安装包使用。不用先装 Python。

安装包在 GitHub Releases：

**[打开下载页](https://github.com/TomHaoZi/TomChat/releases/tag/desktop)**

| 系统 | 下载这个文件 | 打开方式 |
| --- | --- | --- |
| macOS | `TomChat-macOS.zip` | 解开后打开 `TomChat.app` |
| Windows | `TomChat-Windows.zip` | 解开后运行 `TomChat.exe` |

![登录页](images/demo-login.png)

## macOS

1. 下载 `TomChat-macOS.zip`。
2. 双击解开，得到 `TomChat.app`。
3. 第一次打开时，如果系统提示无法验证开发者，在 Finder 里右键 `TomChat.app`，选「打开」，再确认一次。
4. 登录页出现后，按下面的地址连接服务器。

应用需要 macOS 12 或更新版本。麦克风权限用于语音消息和通话，系统询问时选允许。

## Windows

1. 下载 `TomChat-Windows.zip`。
2. 右键压缩包，选「全部解压缩」。
3. 打开解压出来的文件夹，运行 `TomChat.exe`。
4. 如果 Windows 提示「已保护你的电脑」，点「更多信息」，再点「仍要运行」。

## 登录时填哪个地址

![怎么连上服务器](images/demo-connect.png)

- 电脑和树莓派在同一个局域网：地址填 `192.168.0.8`，端口 `8765`。
- 电脑不在这个局域网：先取得当前穿透地址，把整段 `https://……lhr.life` 贴进地址栏。端口可以保持 `8765`，客户端看到 `https` 或 `lhr.life` 后会改走 `wss`。

免费穿透地址会更换。旧地址打不开时，换用树莓派上最新的那一条。穿透怎么工作、地址写在哪里，见 [内网穿透说明](TUNNEL.md)。

登录后的聊天画面：

![两边同时打开同一段对话](images/demo-chat.png)
