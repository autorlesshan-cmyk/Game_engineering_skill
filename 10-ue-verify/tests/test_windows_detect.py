"""用假的 winreg / 假盘符验证：能从未默认安装目录找到 UE。

这条测试存在的理由：12-09 那次能找到 UE，是因为 run.bat 里手工设了 UE_PROJECT；
重写启动器时丢了，探测就退化了。这里用单元测试把"注册表枚举"钉死。
"""
import sys
import types
import unittest
from pathlib import Path

_here = Path(__file__).resolve()
_candidates = [_here.parent.parent / "ue-toolkit" / "scripts",
                _here.parent.parent.parent / "ue-toolkit" / "scripts",
                _here.parent.parent / "vendor"]
for _c in _candidates:
    if (_c / "ue_env.py").is_file():
        sys.path.insert(0, str(_c))
        break
import ue_env  # noqa: E402


class FakeKey:
    def __init__(self, subs=None, values=None):
        self.subs = subs or []
        self.values = values or {}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def make_fake_winreg(tree):
    """tree: {path: {subname: {"InstalledDirectory": value}}}"""
    mod = types.ModuleType("winreg")
    mod.HKEY_LOCAL_MACHINE = "HKLM"
    mod.HKEY_CURRENT_USER = "HKCU"

    def OpenKey(hive, path):
        if path not in tree:
            raise OSError("no key")
        return FakeKey(subs=list(tree[path].keys()))

    def EnumKey(key, i):
        return key.subs[i]

    def QueryInfoKey(key):
        return (len(key.subs), 0, 0)

    def QueryValueEx(key, name):
        cur = tree[getattr(key, "_path", None)] if hasattr(key, "_path") else None
        if cur is None:
            raise OSError("no value")
        return cur[name], 1

    mod.OpenKey = OpenKey
    mod.EnumKey = EnumKey
    mod.QueryInfoKey = QueryInfoKey
    mod.QueryValueEx = QueryValueEx
    return mod


class RegistryDetectTest(unittest.TestCase):
    def test_custom_install_dir_from_registry(self):
        """引擎装在 D:\\unreal engine\\Epic Games\\UE_5.5（非默认路径），必须能从注册表拿到。"""
        tree = {
            r"SOFTWARE\Epic Games\Unreal Engine": {"5.5": {}},
            r"SOFTWARE\Epic Games\Unreal Engine\5.5": {
                "InstalledDirectory": r"D:\unreal engine\Epic Games\UE_5.5"},
        }
        mod = make_fake_winreg(tree)
        # 让 OpenKey 记住 path，供 QueryValueEx 使用
        orig_open = mod.OpenKey

        def OpenKey(hive, path):
            k = orig_open(hive, path)
            k._path = path
            return k

        mod.OpenKey = OpenKey
        sys.modules["winreg"] = mod
        try:
            dirs = ue_env._registry_installed_dirs(platform_id="win32")
        finally:
            sys.modules.pop("winreg", None)
        self.assertTrue(any("unreal engine" in d.lower() for d in dirs),
                        "注册表枚举结果应包含自定义安装目录，实际：%r" % (dirs,))

    def test_non_windows_returns_empty(self):
        self.assertEqual(ue_env._registry_installed_dirs(platform_id="darwin"), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
