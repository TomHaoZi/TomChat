# 下载 TomChat

macOS 和 Windows 都可以直接下载安装包使用。不用下载代码，也不用先装 Python。

安装包在 GitHub Releases：

**[打开下载页](https://github.com/TomHaoZi/TomChat/releases/tag/desktop)**

| 系统 | 下载这个文件 | 打开方式 |
| --- | --- | --- |
| macOS | `TomChat-macOS.zip` | 解开后打开 `TomChat.app`。第一次若被系统拦住，到「隐私与安全性」里选「仍要打开」。 |
| Windows | `TomChat-Setup.exe` | 双击安装。装好后会打开 TomChat。 |

![登录页](images/demo-login.png)

## macOS

1. 下载 `TomChat-macOS.zip`。
2. 双击解开，得到 `TomChat.app`。
3. 第一次打开时，如果系统提示 Apple 无法验证 TomChat 是否包含恶意软件，先点「完成」。
4. 打开「系统设置」，进入「隐私与安全性」，向下滚动到「安全性」。
5. 看到 TomChat 被阻止后，点「打开」或「仍要打开」，再确认一次，并输入登录密码或使用触控 ID。
6. 登录页出现后，填自己的用户名和口令。第一次使用会建立这个账号。

这个提示是因为安装包还没有交给 Apple 做公证，不是下载坏了。按上面的步骤允许一次之后，以后就可以直接打开。

应用需要 macOS 12 或更新版本。麦克风权限用于语音消息和通话，系统询问时选允许。

## Windows

Windows 用户只下载 `TomChat-Setup.exe` 这一个文件。不要下载仓库里的源码，也不要另外安装 Python。

1. 下载 `TomChat-Setup.exe`。
2. 双击这个文件。
3. 如果 Windows 提示「已保护你的电脑」，点「更多信息」，再点「仍要运行」。
4. 按安装窗口点下去。装好后勾选打开 TomChat。
5. 以后从开始菜单或桌面上的 TomChat 打开。

如果只想免安装，也可以下载 `TomChat-Windows.zip`。解开后运行里面的 `TomChat.exe`，并保留同一文件夹里的其他文件。不要只把 `TomChat.exe` 单独拷走。

## 登录

![怎么连上服务器](images/demo-connect.png)

- 第一次使用先点「没有账号，去注册」。已经注册过的，填用户名和口令登录。
- 不要使用别人的账号。
- 电脑和树莓派在同一个局域网时，客户端直接连 `192.168.0.8`。
- 电脑不在这个局域网时，客户端会自动查找树莓派当前的公网地址，并核对签名。不用自己去抄穿透域名。
- 需要手动指定地址时，点登录页上的「连接设置」。

树莓派断电再插上电后，局域网地址仍是 `192.168.0.8`。穿透域名如果变了，新客户端会改连新地址。穿透怎么工作，见 [内网穿透说明](TUNNEL.md)。

登录后的聊天画面：

![两边同时打开同一段对话](images/demo-chat.png)
