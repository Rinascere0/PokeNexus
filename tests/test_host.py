"""被别的程序接住时要满足的事（Pokemon_Battle_Env 的大厅把这个游戏放在它的一页上）。

- 运行期目录由宿主指定：存档、回放、设置都在它之下，一样也不写进本工程的检出
- 内嵌时不碰 QApplication：样式表和调色板只设在自己的窗口上，宿主自己的控件照旧
- 主菜单上的最后一颗按钮是"返回大厅"，只发信号，关不关由宿主决定
- 宿主关闭时调 ``shutdown()``：对局还没结束就先存一份，不弹框
- 素材目录由宿主给
"""

import tempfile
import unittest
from pathlib import Path

from PyQt5.QtCore import QTimer
from PyQt5.QtGui import QPalette
from PyQt5.QtWidgets import QLabel, QMessageBox, QVBoxLayout, QWidget

from nexus.ai.rule_agent import RuleAgent
from nexus.app import replay_service, save_service
from nexus.app.match_controller import ControllerState as S
from nexus.app.paths import DEFAULT, Dirs
from nexus.presentation import theme
from nexus.presentation import settings as settings_module
from nexus.presentation.main_window import MainWindow
from nexus.presentation.settings import Settings
from tests.helpers import registry
from tests.test_assets import fake_assets
from tests.ui_helpers import APP, make_window, press, spin, wait_until

ROOT = Path(__file__).resolve().parents[1]
HOTSEAT = {"ai_players": [], "intercept": [True, True], "seed": 5, "audience": None, "scenario": 0}
ROLES = (QPalette.Window, QPalette.WindowText, QPalette.Base, QPalette.AlternateBase, QPalette.Text, QPalette.Button,
         QPalette.ButtonText, QPalette.ToolTipBase, QPalette.ToolTipText, QPalette.Highlight, QPalette.HighlightedText,
         QPalette.Link)
STATES = ((QPalette.Active, ROLES), (QPalette.Disabled, (QPalette.Text, QPalette.ButtonText, QPalette.WindowText)))


def colours(palette) -> dict:
    """一份调色板里这个游戏设过的那些颜色（``QPalette`` 自己的 ``==`` 只认是不是同一份）。"""
    return dict(((int(state), int(role)), palette.color(state, role).name()) for state, roles in STATES for role in roles)


def embedded(data_root, settings=None, **where) -> MainWindow:
    """一个内嵌的主窗口（不显示）：运行期目录是 ``data_root``，动画关着，AI 不停顿，提示框不弹出来。
    ``where``：转给 ``MainWindow`` 的 ``save_dir`` / ``replay_dir``。"""
    values = {"animations": False, "ai_delay_ms": 0}
    window = MainWindow(registry(), settings if settings is not None else Settings(values), agent_factory=RuleAgent,
                        schedule=lambda _ms, callback: QTimer.singleShot(0, callback),
                        data_root=data_root, embedded=True, **where)
    window.notices, window.asked = [], []
    window.notify = lambda *args: window.notices.append(str(args[-1]))     # type: ignore[assignment]
    window.ask = lambda *args, **kwargs: window.asked.append(args[1]) or QMessageBox.Discard   # type: ignore[assignment]
    return window


class TestDirs(unittest.TestCase):
    def test_a_root_names_the_three_places_under_it(self):
        dirs = Dirs(Path("/nowhere/game"))
        self.assertEqual((dirs.saves, dirs.replays, dirs.settings),
                         (Path("/nowhere/game/saves"), Path("/nowhere/game/replays"),
                          Path("/nowhere/game/saves/settings.json")))

    def test_the_defaults_are_the_repository_itself(self):
        """独立运行时没有宿主：存档、回放、设置在工程根目录下，和从前一样。"""
        self.assertEqual(DEFAULT.root, ROOT)
        self.assertEqual((save_service.SAVE_DIR, replay_service.REPLAY_DIR, settings_module.SETTINGS_FILE),
                         (DEFAULT.saves, DEFAULT.replays, DEFAULT.settings))


class TestSettingsRememberTheirFile(unittest.TestCase):
    def test_settings_read_from_a_missing_file_go_back_to_that_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "data" / "settings.json"              # 还没有这个文件
            settings = Settings.load(path)
            self.assertEqual(settings.to_dict(), Settings().to_dict())
            settings.developer_menu = True
            self.assertEqual(settings.save(), path)                     # 写回宿主给的那一个，不是默认的
            self.assertTrue(Settings.load(path).developer_menu)

    def test_settings_read_from_a_file_go_back_to_that_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            Settings({"developer_menu": True}).save(path)
            settings = Settings.load(path)
            settings.fast_handoff = True
            settings.save()
            loaded = Settings.load(path)
            self.assertEqual((loaded.developer_menu, loaded.fast_handoff), (True, True))

    def test_a_path_given_to_save_wins(self):
        with tempfile.TemporaryDirectory() as folder:
            settings = Settings({"developer_menu": True}, path=Path(folder) / "first.json")
            second = Path(folder) / "second.json"
            settings.save(second)
            self.assertEqual([path.name for path in Path(folder).iterdir()], ["second.json"])


class EmbeddedCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.data = Path(self.folder.name) / "data"
        self.window = embedded(self.data)

    def tearDown(self):
        self.window.shutdown()
        self.window.close()
        spin()
        self.folder.cleanup()

    def saves(self):
        return sorted(entry["name"] for entry in save_service.list_saves(self.window.save_dir))

    def replays(self):
        return sorted(entry["name"] for entry in replay_service.list_replays(self.window.replay_dir))


class TestEmbeddedWindow(EmbeddedCase):
    def test_the_application_is_left_alone(self):
        """应用的样式表和调色板一动不动（那是宿主的）；这个窗口自己的样式表、调色板和独立运行时的一模一样。"""
        with tempfile.TemporaryDirectory() as folder:
            alone = make_window(folder)                                           # 独立运行的窗口：它的样子是基准
            expected = (colours(alone.palette()), alone.menu.font().family())
            alone.shutdown()
            alone.close()
            spin()
        app_sheet, app_colours = APP.styleSheet(), colours(APP.palette())
        self.window.show()
        spin()
        self.assertEqual((APP.styleSheet(), colours(APP.palette())), (app_sheet, app_colours))
        self.assertEqual(self.window.styleSheet(), theme.stylesheet())            # 样子设在自己的窗口上
        self.assertEqual((colours(self.window.palette()), self.window.menu.font().family()), expected)

    def test_it_never_asks_to_be_smaller_than_what_the_lobbys_page_gives(self):
        self.assertEqual((self.window.minimumWidth(), self.window.minimumHeight()), (1130, 700))

    def test_the_last_button_of_the_menu_is_back_to_the_lobby_and_only_signals(self):
        window, seen = self.window, []
        window.leave.connect(lambda: seen.append(True))
        button = window.menu.buttons["quit"]
        self.assertEqual(button.text(), "返回大厅")
        window.show()
        spin()
        press(button)
        spin()
        self.assertEqual(seen, [True])
        self.assertTrue(window.isVisible())                                        # 关不关是宿主的事
        self.assertEqual(window.controller.state, S.IDLE)

    def test_a_standalone_window_still_says_quit_and_closes_on_it(self):
        with tempfile.TemporaryDirectory() as folder:
            window = make_window(folder)
            self.assertEqual(window.menu.buttons["quit"].text(), "退出")
            self.assertEqual((window.minimumWidth(), window.minimumHeight()), (1180, 700))
            press(window.menu.buttons["quit"])
            spin()
            self.assertFalse(window.isVisible())

    def test_everything_the_game_writes_goes_under_the_directory_the_host_gave(self):
        window, data = self.window, self.data
        self.assertEqual((window.save_dir, window.replay_dir, window.settings.path),
                         (data / "saves", data / "replays", data / "saves" / "settings.json"))
        own = (save_service.list_saves(), replay_service.list_replays(), DEFAULT.settings.exists())   # 工程自己的
        window.start(HOTSEAT)
        window.save_game()
        window.export_replay()
        window.settings.developer_menu = True
        window.settings.save()
        self.assertEqual((len(self.saves()), len(self.replays())), (1, 1))
        self.assertTrue(window.settings.path.is_file())
        self.assertEqual((save_service.list_saves(), replay_service.list_replays(), DEFAULT.settings.exists()), own)

    def test_a_folder_named_one_by_one_wins_over_the_root(self):
        window = embedded(self.data, save_dir=self.data / "elsewhere", replay_dir=self.data / "films")
        self.addCleanup(window.shutdown)
        self.assertEqual((window.save_dir, window.replay_dir), (self.data / "elsewhere", self.data / "films"))

    def test_pictures_come_from_where_the_host_says(self):
        shared = fake_assets(Path(self.folder.name) / "assets")
        window = MainWindow(registry(), Settings(), agent_factory=RuleAgent, data_root=self.data, embedded=True,
                            assets=shared)
        self.addCleanup(window.shutdown)
        self.assertEqual(window.assets.shared, shared)
        self.assertEqual(len(window.assets.frames("pikachu", 6)), 3)

    def test_the_host_is_drawn_the_same_with_the_game_in_its_tree(self):
        """宿主把游戏放进自己的一页：宿主自己的控件还是宿主的样子（样式表只往下传，调色板也是）。"""
        host = QWidget()
        host.setObjectName("host")
        host.setStyleSheet('QWidget#host { background: #fefefe; color: #ff0000; } QWidget#host QLabel { color: #ff0000; }')
        host.setFixedSize(400, 300)
        box = QVBoxLayout(host)
        mark = QLabel("the host's own words")
        box.addWidget(mark)
        host.show()
        spin()
        before = host.grab().toImage()
        self.assertEqual(mark.palette().color(QPalette.WindowText).name(), "#ff0000")
        box.addWidget(self.window)                                                 # 宿主把游戏放进自己的一页
        self.window.hide()                                                         # 这里只看宿主自己画得对不对
        spin()
        self.assertEqual(host.grab().toImage(), before)
        self.assertEqual(self.window.palette().color(QPalette.WindowText).name(), theme.TEXT)      # 各是各的样子
        self.window.setParent(None)                                                # 先从宿主那儿拿回来：宿主销毁时不带走它
        host.close()


class TestShutdown(EmbeddedCase):
    def test_with_a_game_on_it_saves_one_quietly_and_ends_the_game(self):
        window = self.window
        window.start(HOTSEAT)
        self.assertNotIn(window.controller.state, (S.IDLE, S.FINISHED))
        window.shutdown()
        self.assertEqual((window.controller.state, window.controller.engine), (S.IDLE, None))
        self.assertEqual((len(self.saves()), window.asked, window.notices), (1, [], []))
        spin(0.2)
        self.assertEqual(window.controller.state, S.IDLE)                         # 排着队的 AI 步骤之后什么都不做

    def test_with_nothing_on_it_just_ends(self):
        self.window.shutdown()
        self.assertEqual((self.window.controller.state, self.saves()), (S.IDLE, []))

    def test_a_finished_game_is_not_saved_again(self):
        window = self.window
        window.start(dict(HOTSEAT, ai_players=[0, 1], audience=0))
        self.assertTrue(wait_until(lambda: window.controller.state == S.FINISHED, limit=60))
        window.shutdown()
        self.assertEqual(self.saves(), [])


if __name__ == "__main__":
    unittest.main()
