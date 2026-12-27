"""English and Simplified Chinese strings for the desktop UI."""

TEXT = {
    "app_title": ("FTP Explorer", "FTP 文件浏览器"),
    "connection": ("FTP Connection", "FTP 连接"),
    "ftp_url": ("FTP URL:", "FTP 地址："),
    "connect": ("Connect", "连接"),
    "disconnect": ("Disconnect", "断开连接"),
    "up": ("↑ Up", "↑ 上级目录"),
    "refresh": ("Refresh", "刷新"),
    "download": ("Download", "下载"),
    "passive": ("Passive Mode", "被动模式"),
    "disconnected": ("Disconnected", "未连接"),
    "connected": ("Connected", "已连接"),
    "working": ("Working...", "处理中..."),
    "operation_failed": ("Operation failed", "操作失败"),
    "remote_path": ("Remote path:", "远程路径："),
    "remote_files": ("Remote Files", "远程文件"),
    "name": ("Name", "名称"),
    "type": ("Type", "类型"),
    "size": ("Size", "大小"),
    "modified": ("Modified", "修改时间"),
    "connection_log": ("Connection Log", "连接日志"),
    "invalid_url": ("Invalid FTP URL", "FTP 地址无效"),
    "login_success": ("Login successful.", "登录成功。"),
    "current_directory": ("Current directory: {}", "当前目录：{}"),
    "connecting": ("Connecting to {}:{} ...", "正在连接 {}:{} ..."),
    "directory_changed": ("Directory changed: {}", "目录已切换：{}"),
    "sorted_newest": ("Sorted by modified time: newest to oldest.", "已按修改时间排序：从新到旧。"),
    "sorted_oldest": ("Sorted by modified time: oldest to newest.", "已按修改时间排序：从旧到新。"),
    "select_file": ("Select a file first.", "请先选择一个文件。"),
    "download_complete": ("Download complete", "下载完成"),
    "saved_to": ("Saved to:\n{}", "保存位置：\n{}"),
    "downloading": ("Downloading: {}", "正在下载：{}"),
    "downloaded": ("Downloaded: {}", "下载完成：{}"),
    "invalid_filename": ("The remote filename contains unsupported control characters.", "远程文件名包含不支持的控制字符。"),
    "wait_before_disconnect": ("Wait for the current operation to finish before disconnecting.", "请等待当前操作完成后再断开连接。"),
    "disconnected_log": ("Disconnected.", "已断开连接。"),
    "error_prefix": ("ERROR: {}", "错误：{}"),
    "interface_error": ("ERROR updating the interface: {}", "界面更新错误：{}"),
}


def translate(key: str, language: str, *args: object) -> str:
    value = TEXT[key][1 if language == "zh" else 0]
    return value.format(*args) if args else value
