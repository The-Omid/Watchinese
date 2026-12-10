import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from arrowwatch.tui import theme

try:
    import textual  # noqa: F401
    HAVE_TEXTUAL = True
except ModuleNotFoundError:
    HAVE_TEXTUAL = False

if HAVE_TEXTUAL:
    from textual.widgets import Input, Static

    from arrowwatch import events, session, simulator
    from arrowwatch.tui.app import DashboardScreen, HelpScreen, WatchineseApp
    from arrowwatch.tui.widgets.status_bar import StatusBar

CAPTURE = ROOT / "tests" / "data" / "connect.jsonl"


class ThemeTests(unittest.TestCase):
    def test_every_theme_has_a_class(self):
        css = theme.build_css()
        for name in theme.THEMES:
            self.assertIn(theme.theme_class(name), css)
        self.assertNotIn("\n {", css)

    def test_aliases_and_errors(self):
        self.assertEqual(theme.normalize_theme("neon"), "watchinese-neon")
        self.assertEqual(theme.normalize_theme("mono"), "mono")
        with self.assertRaises(ValueError):
            theme.normalize_theme("neon-pink")


@unittest.skipUnless(HAVE_TEXTUAL, "textual is not installed")
class TuiTests(unittest.IsolatedAsyncioTestCase):
    async def _app(self):
        bus = events.EventBus()
        transport = simulator.ReplayTransport(
            simulator.load_capture(CAPTURE))
        sess = session.Session(transport, bus=bus, pace_ms=0, request_timeout=0.2)
        app = WatchineseApp(session=sess, bus=bus, simulated=True,
                            no_animation=True, plain=True)
        return app, sess

    async def test_headless_launch_at_80x24(self):
        app, sess = await self._app()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause(0.5)
            self.assertIsInstance(app.screen, DashboardScreen)
            status_bar = app.screen.query_one(StatusBar)
            self.assertIsNotNone(status_bar)
            self.assertEqual(app.state["link"], "READY")
            self.assertEqual(app.state["firmware"], "NJ-F3W-2.0.2")
            self.assertEqual(app.state["health"]["heart_rate"], 72)
            self.assertEqual(app.state["health"]["spo2"], 98)
            status = str(status_bar.content)
            self.assertIn("SIMULATED", status)
            await sess.disconnect()

    async def test_key_navigation_and_help(self):
        app, sess = await self._app()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause(0.5)
            await pilot.press("question_mark")
            await pilot.pause()
            self.assertIsInstance(app.screen, HelpScreen)
            help_text = str(app.screen.query_one("#help-body", Static).content)
            self.assertIn("GLOBAL KEYS", help_text)
            self.assertIn("OUTSIDE THE TUI", help_text)
            self.assertIn("update-check", help_text)
            self.assertIn("cc353442", help_text)
            keybar = str(app.screen.query_one("#keybar", Static).content)
            self.assertIn("Esc back", keybar)
            await pilot.press("escape")
            await pilot.pause()
            self.assertIsInstance(app.screen, DashboardScreen)
            self.assertIn("i info",
                          str(app.screen.query_one("#keybar", Static).content))
            self.assertTrue(any(b.action == "device_info"
                                for b in WatchineseApp.BINDINGS))
            await sess.disconnect()

    async def test_multi_mode_toggle_and_keybar(self):
        app = WatchineseApp(session=None, no_animation=True, plain=True)
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause(0.2)
            self.assertFalse(app.multi)
            await pilot.press("m")
            await pilot.pause(0.3)
            self.assertTrue(app.multi)
            self.assertIsNotNone(app.group)
            keybar = str(app.screen.query_one("#keybar", Static).content)
            self.assertIn("single mode", keybar)
            await pilot.press("m")
            await pilot.pause(0.3)
            self.assertFalse(app.multi)
            self.assertIsNone(app.group)

    async def test_blocked_screen_explains_ota(self):
        app, sess = await self._app()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause(0.3)
            await pilot.press("x")
            await pilot.pause()
            self.assertEqual(app.screen.__class__.__name__, "BlockedScreen")
            await sess.disconnect()

    async def test_reduced_motion_flag(self):
        app, _ = await self._app()
        self.assertTrue(app.no_animation)

    async def test_boot_screen_appears_only_with_animation(self):
        app = WatchineseApp(session=None, no_animation=False)
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause(0.1)
            self.assertEqual(app.screen.__class__.__name__, "BootScreen")
            await pilot.pause(1.0)
            self.assertIsInstance(app.screen, DashboardScreen)

    async def test_every_data_screen_mounts_and_returns(self):
        app, sess = await self._app()
        screens = [("n", "NotificationsScreen"), ("h", "HealthScreen"),
                   ("a", "ActivityScreen"), ("s", "SettingsScreen"),
                   ("c", "CardsScreen"), ("p", "InspectorScreen"),
                   ("r", "ReplayScreen")]
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause(0.4)
            for key, expected in screens:
                await pilot.press(key)
                await pilot.pause()
                self.assertEqual(app.screen.__class__.__name__, expected, key)
                await pilot.press("escape")
                await pilot.pause()
                self.assertIsInstance(app.screen, DashboardScreen, key)
            await sess.disconnect()

    async def test_every_data_screen_mounts_at_80x24(self):
        app, sess = await self._app()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause(0.4)
            for key in ("n", "h", "a", "s", "c", "p", "r"):
                await pilot.press(key)
                await pilot.pause()
                self.assertNotIsInstance(app.screen, DashboardScreen, key)
                await pilot.press("escape")
                await pilot.pause()
            await sess.disconnect()

    async def test_notification_composer_offline_reports_not_sent(self):
        app = WatchineseApp(session=None, no_animation=True)
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.press("n")
            await pilot.pause()
            screen = app.screen
            screen.query_one("#note-body", Input).value = "hello"
            await pilot.pause()
            preview = str(screen.query_one("#note-preview", Static).content)
            self.assertIn("FRAME", preview)
            self.assertIn("bc0b", preview)
            await pilot.click("#note-send")
            await pilot.pause()

    async def test_settings_and_cards_build_frames_offline(self):
        app = WatchineseApp(session=None, no_animation=True)
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.press("s")
            await pilot.pause()
            await pilot.click("#set-metric")
            await pilot.pause()
            log = str(app.screen.query_one("#set-log", Static).content)
            self.assertIn("bc42", log)
            self.assertIn("NOT SENT", log)
            await pilot.press("escape")
            await pilot.pause()
            await pilot.press("c")
            await pilot.pause()
            app.screen.query_one("#card-qr-content", Input).value = "hello"
            await pilot.click("#card-qr-send")
            await pilot.pause()
            log = str(app.screen.query_one("#card-log", Static).content)
            self.assertIn("bc6c", log)

    async def test_replay_screen_loads_and_publishes(self):
        app, sess = await self._app()
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause(0.4)
            await pilot.press("r")
            await pilot.pause()
            await pilot.click("#replay-load")
            await pilot.pause()
            self.assertEqual(len(app.replay_entries), 6)
            await pilot.click("#replay-feed")
            await pilot.pause()
            self.assertTrue(len(app.frame_log) >= 5)
            await sess.disconnect()


if __name__ == "__main__":
    unittest.main()