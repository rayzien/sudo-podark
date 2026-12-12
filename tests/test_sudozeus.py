import io
import json
import os
import sys
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from PIL import Image

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)


def make_png_bytes():
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), (100, 120, 140)).save(buf, format="PNG")
    return buf.getvalue()


class TestOnnxClassifier(unittest.TestCase):
    def test_normalize_pokemon_label_handles_special_chars(self):
        import onnx_classifier

        self.assertEqual(onnx_classifier.normalize_pokemon_label("Weezing"), "weezing")
        self.assertEqual(onnx_classifier.normalize_pokemon_label("Nidoran♀"), "nidoran-f")
        self.assertEqual(onnx_classifier.normalize_pokemon_label("Nidoran♂"), "nidoran-m")
        self.assertEqual(onnx_classifier.normalize_pokemon_label("Flabébé"), "flabebe")

    def test_preprocess_uses_preprocessor_config_mean_std(self):
        import numpy as np
        import onnx_classifier

        with tempfile.TemporaryDirectory() as tmp:
            pre_path = os.path.join(tmp, "preprocessor_config.json")
            with open(pre_path, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "image_mean": [0.5, 0.5, 0.5],
                        "image_std": [0.5, 0.5, 0.5],
                        "size": {"height": 224, "width": 224},
                    },
                    f,
                )
            model_path = os.path.join(tmp, "pokemon.onnx")
            # Solid white pixel (255 -> 1.0) normalized with mean=0.5, std=0.5 => +1.0
            buf = io.BytesIO()
            Image.new("RGB", (16, 16), (255, 255, 255)).save(buf, format="PNG")
            cfg = onnx_classifier.load_preprocessor_config(model_path)
            arr = onnx_classifier.preprocess_image(
                buf.getvalue(),
                target_size=cfg["target_size"],
                mean=cfg["mean"],
                std=cfg["std"],
            )
            self.assertEqual(arr.shape, (1, 3, 224, 224))
            self.assertTrue(np.allclose(arr, 1.0, atol=1e-4))

    def test_classify_image_uses_id2label_not_pokemon_txt_offset(self):
        import numpy as np
        import onnx_classifier

        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = os.path.join(tmp, "config.json")
            with open(cfg_path, "w", encoding="utf-8") as f:
                json.dump({"id2label": {"0": "Bulbasaur", "109": "Weezing"}}, f)
            model_path = os.path.join(tmp, "pokemon.onnx")

            fake_session = MagicMock()
            fake_session.get_inputs.return_value = [SimpleNamespace(name="pixel_values")]
            logits = np.zeros((1, 200), dtype=np.float32)
            logits[0, 109] = 10.0
            fake_session.run.return_value = [logits]

            with patch.object(onnx_classifier, "ONNX_SESSIONS", [(model_path, fake_session)]), \
                 patch.object(onnx_classifier, "ONNX_LABELS", {model_path: {"0": "bulbasaur", "109": "weezing"}}), \
                 patch.object(onnx_classifier, "ONNX_PREPROCESS", {model_path: {"target_size": (224, 224), "mean": [0.5, 0.5, 0.5], "std": [0.5, 0.5, 0.5]}}):
                pred = onnx_classifier.classify_image(make_png_bytes())
            self.assertEqual(pred, "weezing")

    def test_classify_image_returns_none_gracefully_without_numpy_or_ort(self):
        import onnx_classifier

        with patch.object(onnx_classifier, "ONNX_SESSIONS", []), \
             patch.object(onnx_classifier, "init_onnx_models", return_value=False):
            self.assertIsNone(onnx_classifier.classify_image(make_png_bytes()))


class TestPyTorchAndCatcher(unittest.TestCase):
    def test_is_deployment_env_detects_docker_render_and_termux(self):
        import i_catch

        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(i_catch.is_deployment_env())
        with patch.dict(os.environ, {"DOCKER": "1"}, clear=True):
            self.assertTrue(i_catch.is_deployment_env())
        with patch.dict(os.environ, {"RENDER": "true"}, clear=True):
            self.assertTrue(i_catch.is_deployment_env())
        with patch.dict(os.environ, {"TERMUX_VERSION": "0.118.0"}, clear=True):
            self.assertTrue(i_catch.is_deployment_env())

    def test_classify_pokemon_prefers_pytorch_locally_and_onnx_on_deployment(self):
        import i_catch
        import pytorch_classifier
        import onnx_classifier

        fake_img_resp = MagicMock(status_code=200, content=make_png_bytes(), headers={"Content-Type": "image/png"})
        with patch("i_catch.requests.get", return_value=fake_img_resp), \
             patch.object(pytorch_classifier, "classify_image", return_value="weezing") as pt_mock, \
             patch.object(onnx_classifier, "classify_image", return_value="koffing") as onnx_mock:
            with patch.dict(os.environ, {}, clear=True):
                res_local = i_catch.classify_pokemon("https://example.com/p.png", "", "")
                self.assertEqual(res_local, ["weezing"])
                pt_mock.assert_called_once()
                onnx_mock.assert_not_called()

            pt_mock.reset_mock()
            onnx_mock.reset_mock()
            with patch.dict(os.environ, {"DOCKER": "1"}, clear=True):
                res_dep = i_catch.classify_pokemon("https://example.com/p.png", "", "")
                self.assertEqual(res_dep, ["koffing"])
                pt_mock.assert_not_called()
                onnx_mock.assert_called_once()

    def test_classify_pokemon_accepts_base_species_from_local_model(self):
        import i_catch
        import pytorch_classifier

        fake_img_resp = MagicMock(status_code=200, content=make_png_bytes(), headers={"Content-Type": "image/png"})
        with patch("i_catch.requests.get", return_value=fake_img_resp), \
             patch.dict(os.environ, {}, clear=True), \
             patch.object(pytorch_classifier, "classify_image", return_value="deoxys"):
            res = i_catch.classify_pokemon("https://example.com/p.png", "", "")
            self.assertEqual(res, ["deoxys"])

    def test_query_huggingface_uses_router_url_and_fails_fast_on_400(self):
        import i_catch

        mock_resp = MagicMock(status_code=400)
        mock_resp.json.return_value = {"error": "Model not supported by provider hf-inference"}
        with patch("i_catch.requests.post", return_value=mock_resp) as post_mock:
            res = i_catch.query_huggingface(b"123", "hf_test", "imjeffhi/pokemon_classifier")
        self.assertIsNone(res)
        called_url = post_mock.call_args[0][0]
        self.assertTrue(called_url.startswith("https://router.huggingface.co/hf-inference/models/"))
        self.assertNotIn("api-inference.huggingface.co", called_url)
        self.assertEqual(post_mock.call_count, 1)

    def test_extract_hint_matches_normal_and_multiword_pokemon(self):
        import i_catch

        all_pokes = ["weezing", "mr-mime", "tapu-koko", "ho-oh", "farfetchd"]
        self.assertEqual(i_catch.extract_hint_matches("The pokémon is W\\_e\\_i\\_g.", all_pokes), ["weezing"])
        self.assertEqual(i_catch.extract_hint_matches("The pokémon is T\\_p\\_ K\\_k\\_.", all_pokes), ["tapu-koko"])
        self.assertEqual(i_catch.extract_hint_matches("The pokémon is M\\_. M\\_m\\_.", all_pokes), ["mr-mime"])
        self.assertEqual(i_catch.extract_hint_matches("The pokémon is H\\_-\\_h.", all_pokes), ["ho-oh"])

    def test_spawn_schedules_fallback_hint_when_ai_returns_none(self):
        import i_catch

        bot = MagicMock()
        msg = {
            "author": {"id": i_catch.POKETWO_ID},
            "content": "",
            "channel_id": "1580095358518829067",
            "guild_id": "1580095357411663995",
            "embeds": [
                {
                    "title": "A wild pokémon has appeared!",
                    "description": "Guess the pokémon",
                    "image": {"url": "https://example.com/spawn.jpg"},
                }
            ],
        }
        resp = MagicMock()
        resp.event.message = True
        resp.parsed.auto.return_value = msg

        started_threads = []

        class ImmediateThread:
            def __init__(self, target=None, args=(), daemon=None):
                self._target = target
                self._args = args

            def start(self):
                started_threads.append(self._target.__name__)
                if self._target.__name__ != "delayed_fallback_hint":
                    self._target(*self._args)

        with patch("i_catch.get_node_state", return_value={"catch_enabled": True, "pokemon_channel": "1580095358518829067"}), \
             patch("i_catch.read_config", return_value={"image_catch_enabled": "true"}), \
             patch("i_catch.classify_pokemon", return_value=None), \
             patch("threading.Thread", side_effect=ImmediateThread):
            i_catch.on_message(resp, bot, "tok")

        self.assertIn("delayed_fallback_hint", started_threads)


class TestTextCommands(unittest.TestCase):
    def test_help_returns_embedded_markdown_blockquote_and_includes_new_commands(self):
        import commands

        lines, title, text_msg = commands.get_help_manifest(".", "")
        self.assertIn("System Command Guide", title)
        self.assertTrue(text_msg.lstrip().startswith("> "))
        self.assertIn(".help", text_msg)
        self.assertIn(".prefix", text_msg)
        self.assertIn(".say", text_msg)
        self.assertIn(".set cid", text_msg)
        self.assertIn(".hftoken", text_msg)

    def test_execute_sends_text_message_directly(self):
        import commands

        bot = MagicMock()
        commands.execute(
            content=".help",
            prefix=".",
            state={"prefix": ".", "catch_enabled": True},
            token="tok",
            channel_id="12345",
            author_id="999",
            author_name="tester",
            bot=bot,
            update_state_func=MagicMock(),
        )
        bot.sendMessage.assert_called_once()
        chan_arg, msg_arg = bot.sendMessage.call_args[0]
        self.assertEqual(chan_arg, "12345")
        self.assertTrue(msg_arg.lstrip().startswith("> "))

    def test_say_echoes_exact_message_and_prefix_updates_state(self):
        import commands

        bot = MagicMock()
        updater = MagicMock()

        commands.execute(".say hello pikachu", ".", {"prefix": "."}, "tok", "111", "9", "u", bot, updater)
        bot.sendMessage.assert_called_once_with("111", "hello pikachu")

        bot.reset_mock()
        commands.execute(".prefixx !", ".", {"prefix": "."}, "tok", "111", "9", "u", bot, updater)
        updater.assert_called_once_with("tok", {"prefix": "!"})
        bot.sendMessage.assert_called_once()
        self.assertIn("!", bot.sendMessage.call_args[0][1])

    def test_set_cid_and_hftoken_commands_update_state_and_mask_secret(self):
        import commands

        bot = MagicMock()
        updater = MagicMock()

        with patch("commands.core_commands.write_config") as wc_mock:
            commands.execute(".set cid", ".", {"prefix": "."}, "tok", "987654321", "9", "u", bot, updater)
            updater.assert_called_with("tok", {"pokemon_channel": "987654321"})
            wc_mock.assert_called_with({"pokemon_channel": "987654321"})
            self.assertIn("987654321", bot.sendMessage.call_args[0][1])

            bot.reset_mock()
            updater.reset_mock()
            wc_mock.reset_mock()
            secret = "hf_TestSecretToken123456789"
            commands.execute(f".hftoken {secret}", ".", {"prefix": "."}, "tok", "987654321", "9", "u", bot, updater)
            updater.assert_called_with("tok", {"huggingface_token": secret})
            wc_mock.assert_called_with({"huggingface_token": secret})
            sent_text = bot.sendMessage.call_args[0][1]
            self.assertNotIn(secret, sent_text)
            self.assertIn("hf_Tes", sent_text)
            self.assertIn("6789", sent_text)

    def test_is_authorized_accepts_bot_user_id_without_network(self):
        import utils

        with patch("utils.read_config", return_value={"listener_id": "self"}), \
             patch("utils.get_self_id", return_value=""):
            self.assertTrue(utils.is_authorized("555", token="tok", bot_user_id="555"))
            self.assertFalse(utils.is_authorized("777", token="tok", bot_user_id="555"))


class TestBootstrapAndTermux(unittest.TestCase):
    def test_termux_and_bootstrap_guards(self):
        import main

        with patch.dict(os.environ, {"TERMUX_VERSION": "0.118"}, clear=True):
            self.assertTrue(main.is_termux())
        with patch.dict(os.environ, {"PREFIX": "/data/data/com.termux/files/usr"}, clear=True):
            self.assertTrue(main.is_termux())
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(main.is_termux())

        with patch.dict(os.environ, {"DOCKER": "1"}, clear=True):
            self.assertFalse(main.should_bootstrap_venv())
        with patch.dict(os.environ, {"RENDER": "true"}, clear=True):
            self.assertFalse(main.should_bootstrap_venv())
        with patch.dict(os.environ, {"DARK_BOOTSTRAPPED": "1"}, clear=True):
            self.assertFalse(main.should_bootstrap_venv())

    def test_build_bootstrap_install_plan_for_termux_vs_desktop(self):
        import main

        with patch.dict(os.environ, {"TERMUX_VERSION": "0.118"}, clear=True):
            plan = main.build_bootstrap_install_plan()
            self.assertTrue(plan["use_system_site_packages"])
            self.assertFalse(plan["install_pytorch"])
            self.assertNotIn("onnxruntime", " ".join(plan["pip_packages"]))
            self.assertNotIn("ImageHash", " ".join(plan["pip_packages"]))

        with patch.dict(os.environ, {}, clear=True):
            plan = main.build_bootstrap_install_plan()
            self.assertFalse(plan["use_system_site_packages"])
            self.assertTrue(plan["install_pytorch"])

    def test_ensure_default_config_only_creates_if_missing(self):
        import main

        with tempfile.TemporaryDirectory() as tmp:
            cfg = os.path.join(tmp, "config.txt")
            created = main.ensure_default_config(cfg)
            self.assertTrue(created)
            self.assertTrue(os.path.exists(cfg))
            with open(cfg, "w", encoding="utf-8") as f:
                f.write("token=KEEP_ME\n")
            created_again = main.ensure_default_config(cfg)
            self.assertFalse(created_again)
            with open(cfg, "r", encoding="utf-8") as f:
                self.assertEqual(f.read(), "token=KEEP_ME\n")

    def test_find_available_port_and_browser_policy(self):
        import socket
        import main

        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(("127.0.0.1", 0))
        sock.listen(1)
        busy_port = sock.getsockname()[1]
        try:
            chosen = main.find_available_port(busy_port, max_tries=5)
            self.assertNotEqual(chosen, busy_port)
            self.assertGreater(chosen, busy_port)
        finally:
            sock.close()

        with patch.dict(os.environ, {"TERMUX_VERSION": "0.118"}, clear=True):
            self.assertFalse(main.should_open_browser())
        with patch.dict(os.environ, {}, clear=True):
            self.assertTrue(main.should_open_browser())


class TestWebUIAndCatchUpdates(unittest.TestCase):
    def test_caught_message_strips_discord_emoji_id_and_broadcasts_name(self):
        import i_catch

        bot = MagicMock()
        msg = {
            "author": {"id": i_catch.POKETWO_ID},
            "content": "Congratulations <@999>! You caught a Level 42 Bellsprout<:male:1207734084210532483> (36.02%)!",
            "channel_id": "1580095358518829067",
            "guild_id": "1580095357411663995",
            "embeds": [],
        }
        resp = MagicMock()
        resp.event.message = True
        resp.parsed.auto.return_value = msg

        with tempfile.TemporaryDirectory() as tmp:
            fake_ptxt = os.path.join(tmp, "pokemon.txt")
            fake_db = os.path.join(tmp, "learned_pokemon.json")
            with open(fake_ptxt, "w", encoding="utf-8") as f:
                f.write("bulbasaur\nbellsprout\n")
            with patch("i_catch.POKEMON_TXT_PATH", fake_ptxt), \
                 patch("visual_memory.DEFAULT_DB_PATH", fake_db), \
                 patch("i_catch.get_node_state", return_value={"catch_enabled": True, "pokemon_channel": "1580095358518829067"}), \
                 patch("i_catch.read_config", return_value={}), \
                 patch("utils.get_self_info", return_value={"id": "999", "username": "u", "global_name": "u"}), \
                 patch("i_catch.log_to_nexus") as log_nexus_mock, \
                 patch("web_server.broadcast_engine_state") as bcast_mock:
                i_catch.on_message(resp, bot, "tok")

        bcast_mock.assert_called_with("caught", "Bellsprout")
        self.assertEqual(log_nexus_mock.call_args[0][0], "Bellsprout")

    def test_web_server_has_history_and_root_page_routes(self):
        from aiohttp.test_utils import AioHTTPTestCase
        import web_server

        app = web_server.build_app() if hasattr(web_server, "build_app") else None
        self.assertIsNotNone(app)
        paths = [r.resource.canonical for r in app.router.routes()]
        self.assertIn("/api/history", paths)
        self.assertIn("/api/interact/click", paths)
        self.assertIn("/api/interact/react", paths)

    def test_common_js_handles_logs_batch_newest_first_and_all_onclick_handlers(self):
        import re

        with open(os.path.join(ROOT_DIR, "common", "common.js"), "r", encoding="utf-8") as f:
            common_js = f.read()
        with open(os.path.join(ROOT_DIR, "common", "navigationbar.js"), "r", encoding="utf-8") as f:
            nav_js = f.read()
        with open(os.path.join(ROOT_DIR, "common", "menue.js"), "r", encoding="utf-8") as f:
            menu_js = f.read()

        # Handles WS 'logs' initial batch and i_catch.py log strings
        self.assertIn("frame.type === 'logs'", common_js)
        self.assertIn("Identified candidates:", common_js)
        self.assertIn("[HINT RECEIVED]", common_js)
        self.assertIn("[HINT SOLVER]", common_js)

        # Keeps structuredCatches newest-first without reversing
        self.assertIn("structuredCatches.unshift(log)", common_js)
        self.assertNotIn("structuredCatches].reverse()", common_js)

        # All onclick handlers across pages/*.html exist in JS
        all_js = common_js + "\n" + nav_js + "\n" + menu_js
        pages_dir = os.path.join(ROOT_DIR, "pages")
        for fname in os.listdir(pages_dir):
            if not fname.endswith(".html"):
                continue
            with open(os.path.join(pages_dir, fname), "r", encoding="utf-8") as f:
                html = f.read()
            combined = all_js + "\n" + html
            for fn_name in re.findall(r'onclick="([a-zA-Z_][a-zA-Z0-9_]*)\(', html):
                defined = (
                    f"function {fn_name}(" in combined
                    or f"window.{fn_name}" in combined
                )
                self.assertTrue(defined, f"{fname} calls missing onclick handler {fn_name}()")


class TestCustomCommandVisualMemoryAndZeusBrand(unittest.TestCase):
    def test_custom_command_sets_message_count_and_off(self):
        import commands

        bot = MagicMock()
        updater = MagicMock()

        with patch("commands.core_commands.write_config") as wc_mock, \
             patch("commands.core_commands.read_config", return_value={"spam_channel_id": ""}):
            commands.execute(".custom hello world 25", ".", {"prefix": "."}, "tok", "1580095358518829067", "9", "u", bot, updater)
            expected = {
                "spam_custom_message": "hello world",
                "spam_count": "25",
                "spam_infinity": "false",
                "spam_sent_count": "0",
                "spam_enabled": "true",
                "spam_channel_id": "1580095358518829067",
            }
            wc_mock.assert_called_with(expected)
            self.assertIn("25", bot.sendMessage.call_args[0][1])

            bot.reset_mock()
            wc_mock.reset_mock()
            commands.execute(".custom sup inf", ".", {"prefix": "."}, "tok", "1580095358518829067", "9", "u", bot, updater)
            wc_mock.assert_called_with({
                "spam_custom_message": "sup",
                "spam_count": "0",
                "spam_infinity": "true",
                "spam_sent_count": "0",
                "spam_enabled": "true",
                "spam_channel_id": "1580095358518829067",
            })

            bot.reset_mock()
            wc_mock.reset_mock()
            commands.execute(".custom off", ".", {"prefix": "."}, "tok", "1580095358518829067", "9", "u", bot, updater)
            wc_mock.assert_called_with({"spam_enabled": "false"})

    def test_visual_memory_learns_and_recalls_missed_pokemon_next_time(self):
        import visual_memory

        buf = io.BytesIO()
        img = Image.new("RGB", (64, 64), (20, 40, 60))
        for x in range(32):
            for y in range(64):
                img.putpixel((x, y), (220, 200, 30))
        img.save(buf, format="PNG")
        img_bytes = buf.getvalue()

        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "learned_pokemon.json")
            self.assertIsNone(visual_memory.lookup_pokemon_image(img_bytes, db_path=db_path))
            visual_memory.learn_pokemon_image(img_bytes, "Zeraora", db_path=db_path)
            self.assertEqual(visual_memory.lookup_pokemon_image(img_bytes, db_path=db_path), "zeraora")

    def test_caught_by_other_user_learns_spawn_image_for_next_time(self):
        import i_catch

        img_bytes = make_png_bytes()
        i_catch.CHANNEL_IMAGE_BYTES["1580095358518829067"] = img_bytes
        bot = MagicMock()
        msg = {
            "author": {"id": i_catch.POKETWO_ID},
            "content": "Congratulations <@888>! You caught a Level 50 Iron Valiant!",
            "channel_id": "1580095358518829067",
            "guild_id": "1580095357411663995",
            "embeds": [],
        }
        resp = MagicMock()
        resp.event.message = True
        resp.parsed.auto.return_value = msg

        with tempfile.TemporaryDirectory() as tmp:
            fake_ptxt = os.path.join(tmp, "pokemon.txt")
            with open(fake_ptxt, "w", encoding="utf-8") as f:
                f.write("bulbasaur\n")
            with patch("i_catch.POKEMON_TXT_PATH", fake_ptxt), \
                 patch("i_catch.get_node_state", return_value={"catch_enabled": True, "pokemon_channel": "1580095358518829067"}), \
                 patch("i_catch.read_config", return_value={}), \
                 patch("utils.get_self_info", return_value={"id": "999", "username": "me", "global_name": "me"}), \
                 patch("i_catch.log_to_nexus"), \
                 patch("visual_memory.learn_pokemon_image") as learn_mock:
                i_catch.on_message(resp, bot, "tok")

        learn_mock.assert_called_once_with(img_bytes, "Iron Valiant")

    def test_dark_zeus_branding_and_readme_quote(self):
        import main
        import commands

        self.assertEqual(main.PROJECT_NAME, "DARK ZEUS")
        _, _, help_text = commands.get_help_manifest(".", "")
        self.assertIn("DARK ZEUS", help_text)
        self.assertNotIn("PROJECT DARK", help_text)
        self.assertIn(".custom", help_text)

        with open(os.path.join(ROOT_DIR, "README.md"), "r", encoding="utf-8") as f:
            readme = f.read()
        self.assertIn("DARK ZEUS", readme)
        self.assertIn("darkZeus", readme)
        self.assertIn("14-year-old me for the idea", readme)
        self.assertIn("https://github.com/rayzien", readme)
        self.assertNotIn("pheonix14", readme)
        self.assertNotIn("PROJECT DARK", readme)


class TestZeusLatestRequirements(unittest.TestCase):
    def test_balance_checker_enforces_6_hour_interval(self):
        import i_catch

        self.assertEqual(i_catch.BALANCE_CHECK_INTERVAL, 21600)
        now = 1_800_000_000.0
        self.assertTrue(i_catch.should_send_balance_check({}, now=now))
        self.assertFalse(
            i_catch.should_send_balance_check({"last_balance_check": str(int(now - 21500))}, now=now)
        )
        self.assertTrue(
            i_catch.should_send_balance_check({"last_balance_check": str(int(now - 21601))}, now=now)
        )

    def test_spawner_resolves_unified_channel_from_profiles(self):
        import spawner

        self.assertEqual(
            spawner.resolve_target_channels({"pokemon_channel": "111, 222", "spam_channel_id": "999"}),
            ["111", "222"],
        )
        self.assertEqual(
            spawner.resolve_target_channels({"pokemon_channel": "", "spam_channel_id": "333"}),
            ["333"],
        )

    def test_settings_page_and_pfp_helpers(self):
        with open(os.path.join(ROOT_DIR, "pages", "settings.html"), "r", encoding="utf-8") as f:
            settings_html = f.read()
        self.assertNotIn('id="spam_channel_id"', settings_html)
        self.assertNotIn("loadDiscordServers('spam_channel_id'", settings_html)
        self.assertIn("/pages/profiles.html", settings_html)

        with open(os.path.join(ROOT_DIR, "common", "common.js"), "r", encoding="utf-8") as f:
            common_js = f.read()
        self.assertIn("getDiscordAvatarUrl", common_js)
        self.assertIn("embed/avatars/", common_js)
        self.assertIn("localConfig.spam_channel_id = channelsVal", common_js)

    def test_status_history_last_command_reports_caught_missed_and_added_new(self):
        import commands

        sample_history = [
            {"time": "12:03:00", "name": "Gastly", "rarity": "COMMON", "status": "success", "details": "14"},
            {"time": "12:02:00", "name": "Zeraora", "rarity": "MYTHICAL", "status": "failed", "details": "Fled", "learned_name": "Zeraora"},
            {"time": "12:01:00", "name": "Remoraid", "rarity": "COMMON", "status": "success", "details": "8"},
        ]
        bot = MagicMock()
        for cmd_text in [".status history las 3", ".status history last 3"]:
            bot.reset_mock()
            with patch("web_server.load_history", return_value=sample_history), \
                 patch("visual_memory.load_learned_db", return_value={"zeraora": {"name": "Zeraora"}}):
                commands.execute(cmd_text, ".", {"prefix": ".", "catch_enabled": True}, "tok", "12345", "9", "u", bot, MagicMock())
            bot.sendMessage.assert_called_once()
            reply = bot.sendMessage.call_args[0][1]
            self.assertIn("Gastly", reply)
            self.assertIn("Zeraora", reply)
            self.assertIn("Remoraid", reply)
            self.assertIn("Caught", reply)
            self.assertIn("Couldn't Catch", reply)
            self.assertIn("Added New", reply)

    def test_engine_state_stored_on_server_and_missed_broadcast_on_flee(self):
        import web_server
        import i_catch

        web_server.broadcast_engine_state("catch_sent", "Pikachu")
        self.assertEqual(web_server.CURRENT_ENGINE_STATE["state"], "catch_sent")
        self.assertEqual(web_server.CURRENT_ENGINE_STATE["image_url"], "Pikachu")

        bot = MagicMock()
        resp = MagicMock()
        resp.event.message = True
        resp.parsed.auto.return_value = {
            "author": {"id": i_catch.POKETWO_ID},
            "content": "Wild Zeraora fled!",
            "channel_id": "1580095358518829067",
            "guild_id": "1580095357411663995",
            "embeds": [],
        }
        with tempfile.TemporaryDirectory() as tmp:
            fake_ptxt = os.path.join(tmp, "pokemon.txt")
            with open(fake_ptxt, "w", encoding="utf-8") as f:
                f.write("bulbasaur\n")
            with patch("i_catch.POKEMON_TXT_PATH", fake_ptxt), \
                 patch("i_catch.get_node_state", return_value={"catch_enabled": True, "pokemon_channel": "1580095358518829067"}), \
                 patch("i_catch.read_config", return_value={}), \
                 patch("i_catch.log_to_nexus"), \
                 patch("i_catch._remember_pokemon", return_value=(True, True)), \
                 patch("web_server.broadcast_engine_state") as bcast_mock:
                i_catch.on_message(resp, bot, "tok")
        bcast_mock.assert_called_with("missed", "Zeraora")

    def test_open_source_and_6_hour_copy(self):
        with open(os.path.join(ROOT_DIR, "README.md"), "r", encoding="utf-8") as f:
            readme = f.read()
        self.assertNotIn("GOING PRIVATE", readme.upper())
        self.assertIn("100% open source", readme.lower())

        with open(os.path.join(ROOT_DIR, "pages", "about.html"), "r", encoding="utf-8") as f:
            about_html = f.read()
        self.assertNotIn("PROJECT<br><em>DARK</em>", about_html)
        self.assertIn("100% open source", about_html.lower())

        with open(os.path.join(ROOT_DIR, "pages", "index.html"), "r", encoding="utf-8") as f:
            index_html = f.read()
        self.assertIn("every 6 hours", index_html)
        self.assertNotIn("every 5 hours", index_html)
        self.assertIn("/assets/pokecoin.png", index_html)

    def test_zero_emojis_and_custom_pokecoin_plus_not_caught_audio(self):
        import re

        emoji_re = re.compile(r"[\U0001F000-\U0001FAFF\u2B50\u26A0\u2699\u2601\u2139\uFE0F\u200D]")
        skip_dirs = {".venv", "__pycache__", ".git", "models", "node_modules"}
        exts = (".py", ".html", ".js", ".css", ".md")
        bad_lines = []
        for root, dirs, files in os.walk(ROOT_DIR):
            dirs[:] = [d for d in dirs if d not in skip_dirs]
            for fn in files:
                if not fn.endswith(exts):
                    continue
                p = os.path.join(root, fn)
                with open(p, "r", encoding="utf-8", errors="ignore") as f:
                    for lineno, line in enumerate(f, 1):
                        if fn == "test_sudozeus.py":
                            continue
                        if emoji_re.search(line):
                            bad_lines.append(f"{os.path.relpath(p, ROOT_DIR)}:{lineno}: {line.strip()[:80]}")
        self.assertEqual(bad_lines, [], f"Found disallowed emojis: {bad_lines[:10]}")

        self.assertTrue(os.path.isfile(os.path.join(ROOT_DIR, "assets", "pokecoin.png")))
        self.assertTrue(os.path.isfile(os.path.join(ROOT_DIR, "assets", "notif_pokeball.png")))
        self.assertTrue(os.path.isfile(os.path.join(ROOT_DIR, "assets", "favicon.png")))
        self.assertTrue(os.path.isfile(os.path.join(ROOT_DIR, "favicon.ico")))
        self.assertTrue(os.path.isfile(os.path.join(ROOT_DIR, "assets", "pokemon_not_caught.mp3")))
        with open(os.path.join(ROOT_DIR, "common", "common.js"), "r", encoding="utf-8") as f:
            js = f.read()
        self.assertIn("/assets/pokemon_not_caught.mp3", js)
        self.assertIn("renderedSig", js)

        with open(os.path.join(ROOT_DIR, "common", "navigationbar.js"), "r", encoding="utf-8") as f:
            nav_js = f.read()
        self.assertIn("/assets/notif_pokeball.png", nav_js)

        for rel in ["index.html"] + [os.path.join("pages", fn) for fn in os.listdir(os.path.join(ROOT_DIR, "pages")) if fn.endswith(".html")]:
            with open(os.path.join(ROOT_DIR, rel), "r", encoding="utf-8") as f:
                h = f.read()
            self.assertIn("/assets/favicon.png", h, f"{rel} missing /assets/favicon.png")
            self.assertIn("/favicon.ico", h, f"{rel} missing /favicon.ico")

        with open(os.path.join(ROOT_DIR, "pages", "premium.html"), "r", encoding="utf-8") as f:
            prem_html = f.read()
        self.assertIn("DARK ZEUS", prem_html)

        with open(os.path.join(ROOT_DIR, "DEPLOYMENT_GUIDE.md"), "r", encoding="utf-8") as f:
            dg = f.read()
        self.assertNotIn("GOING 100% PRIVATE", dg.upper())
        self.assertIn("100% open source", dg.lower())

    def test_dark_zeus_only_title_no_premium_edition_and_unlimited_tokens_channels(self):
        import utility_controller
        import spawner

        # 1. All HTML pages use exact title <title>DARK ZEUS</title> only and zero Premium links in nav/footer
        html_files = ["index.html"] + [
            os.path.join("pages", fn)
            for fn in os.listdir(os.path.join(ROOT_DIR, "pages"))
            if fn.endswith(".html")
        ]
        for rel in html_files:
            with open(os.path.join(ROOT_DIR, rel), "r", encoding="utf-8") as f:
                content = f.read()
            self.assertIn("<title>DARK ZEUS</title>", content, f"{rel} title must be DARK ZEUS only")
            if rel != os.path.join("pages", "premium.html"):
                self.assertNotIn("premium", content.lower(), f"{rel} still mentions premium")

        # 2. Navigation, menu, docs, main, web_server, image_renderer, help have no Premium Edition pitch
        for rel in [
            os.path.join("common", "navigationbar.js"),
            os.path.join("common", "menue.js"),
            os.path.join("commands", "help_command.py"),
            "main.py",
            "web_server.py",
            "image_renderer.py",
            "README.md",
            "DEPLOYMENT_GUIDE.md",
        ]:
            with open(os.path.join(ROOT_DIR, rel), "r", encoding="utf-8") as f:
                txt = f.read()
            self.assertNotIn("premium", txt.lower(), f"{rel} still references premium")

        # 3. No artificial server/channel/user/account caps in common.js
        with open(os.path.join(ROOT_DIR, "common", "common.js"), "r", encoding="utf-8") as f:
            cjs = f.read()
        self.assertNotIn("Maximum 5 servers", cjs)
        self.assertNotIn("Maximum 10 channels", cjs)
        self.assertNotIn("Maximum 3 users", cjs)
        self.assertNotIn("accountCount < 2", cjs)
        self.assertIn("getAccountKeys", cjs)

        # 4. Unlimited accounts (token3, token4, ...) in utility_controller and spawner
        sample_cfg = {
            "token": "tok_1",
            "pokemon_channel": "ch1",
            "token2": "tok_2",
            "pokemon_channel2": "ch2",
            "token3": "tok_3",
            "pokemon_channel3": "ch3a,ch3b,ch3c",
        }
        with patch("utility_controller.read_config", return_value=sample_cfg):
            st3 = utility_controller.get_node_state("tok_3")
        self.assertEqual(st3["pokemon_channel"], "ch3a,ch3b,ch3c")
        self.assertEqual(
            spawner.resolve_target_channels(sample_cfg, token="tok_3"),
            ["ch3a", "ch3b", "ch3c"],
        )

    def test_dark_red_theme_portrait_popup_notif_history_logs_sync_and_supabase(self):
        import web_server
        import supabase

        # 1. Dark red theme + portrait popup menu + logs white-bg bug fixed + notif history panel
        with open(os.path.join(ROOT_DIR, "common", "style.css"), "r", encoding="utf-8") as f:
            css = f.read()
        self.assertIn("orientation: portrait", css)
        self.assertIn(".notif-history-panel", css)
        self.assertIn("color: rgba(255, 255, 255, .92)", css)

        with open(os.path.join(ROOT_DIR, "common", "navigationbar.js"), "r", encoding="utf-8") as f:
            nav_js = f.read()
        self.assertIn("notif-history-panel", nav_js)
        self.assertIn("clearNotifHistory", nav_js)

        with open(os.path.join(ROOT_DIR, "common", "common.js"), "r", encoding="utf-8") as f:
            cjs = f.read()
        self.assertIn("toggleNotifHistory", cjs)
        self.assertIn("clearNotifHistory", cjs)
        self.assertIn("recordNotificationEvent", cjs)
        self.assertNotIn("#0affe4", cjs)
        self.assertNotIn("#c7ff3a", cjs)

        with open(os.path.join(ROOT_DIR, "pages", "logs.html"), "r", encoding="utf-8") as f:
            logs_html = f.read()
        self.assertNotIn("background:var(--c3)", logs_html)
        self.assertIn("log-filter-bar", logs_html)
        self.assertIn("clearLogsView", logs_html)

        # 2. Terminal sync + /api/logs/clear route
        app = web_server.build_app()
        paths = [r.resource.canonical for r in app.router.routes()]
        self.assertIn("/api/logs/clear", paths)
        self.assertTrue(callable(getattr(web_server, "install_terminal_sync", None)))

        # 3. supabase.py zeus_* tables + CRUD isolation + resume helper
        self.assertEqual(
            supabase.SUPABASE_TABLES,
            ["zeus_config", "zeus_history", "zeus_visual_memory", "zeus_logs", "zeus_runtime_state"],
        )
        for tbl in supabase.SUPABASE_TABLES:
            self.assertTrue(tbl.startswith("zeus_"))
            self.assertIn(tbl, supabase.SCHEMA_SQL)

        store = supabase.SupabaseStore(url="https://example.supabase.co", api_key="test_key", enabled=True)
        self.assertTrue(store.is_configured())
        with patch("supabase.requests.post") as post_mock, \
             patch("supabase.requests.get") as get_mock:
            post_mock.return_value = SimpleNamespace(status_code=201, text="[]", json=lambda: [])
            get_mock.return_value = SimpleNamespace(
                status_code=200,
                text='[{"key":"prefix","value":"!"}]',
                json=lambda: [{"key": "prefix", "value": "!"}],
            )
            self.assertTrue(store.push_config({"prefix": "!", "spam_sent_count": "12"}))
            self.assertEqual(store.pull_config(), {"prefix": "!"})
            self.assertEqual(post_mock.call_args[0][0], "https://example.supabase.co/rest/v1/zeus_config")

    def test_profiles_compact_ui_server_pfp_checkboxes_and_supabase_full_backup(self):
        import supabase

        with open(os.path.join(ROOT_DIR, "pages", "profiles.html"), "r", encoding="utf-8") as f:
            prof_html = f.read()
        self.assertIn("profiles-shell", prof_html)
        self.assertIn("profiles-grid", prof_html)

        with open(os.path.join(ROOT_DIR, "common", "style.css"), "r", encoding="utf-8") as f:
            css = f.read()
        for sel in (".profiles-shell", ".profiles-grid", ".edit-account-layout", ".zeus-checkbox", ".guild-pfp-monogram", ".channel-chip"):
            self.assertIn(sel, css)

        with open(os.path.join(ROOT_DIR, "common", "common.js"), "r", encoding="utf-8") as f:
            cjs = f.read()
        self.assertIn("getDiscordGuildIconHtml", cjs)
        self.assertIn("zeus-checkbox", cjs)
        self.assertIn("edit-account-layout", cjs)

        # Verify sync_startup_state backs up local config keys & initial history into Supabase
        fake_store = MagicMock()
        fake_store.is_configured.return_value = True
        fake_store.access_token = ""
        fake_store.pull_config.return_value = {}
        fake_store.pull_visual_memory.return_value = {}
        fake_store.pull_history.return_value = []
        fake_store.pull_logs.return_value = []
        fake_store.load_runtime_state.return_value = {}

        sample_hist = [{"time": "10:00:00", "name": "Pikachu", "rarity": "COMMON", "status": "success"}]
        with patch("supabase.get_supabase_store", return_value=fake_store), \
             patch("supabase.read_config", return_value={"token": "t", "prefix": "."}), \
             patch("utils.write_config"), \
             patch("visual_memory.load_learned_db", return_value={"abcd": "pikachu"}), \
             patch("web_server.STRUCTURED_LOGS", list(sample_hist)), \
             patch("web_server.LOGS", [{"time": "10:00:00", "msg": "ready"}]):
            self.assertTrue(supabase.sync_startup_state())
        fake_store.push_config.assert_called()
        fake_store.push_history_batch.assert_called_once()

    def test_afk_auto_responder_uses_phrases_txt_and_listener_includes_assigned_user(self):
        import utility_controller
        import utils
        import supabase

        phrases = utility_controller.load_afk_phrases()
        self.assertGreaterEqual(len(phrases), 15)

        # Simulate incoming DM when afk_enabled=true and afk_msg1 is blank
        bot = MagicMock()
        bot.gateway.session.user = {"id": "1580094946373804120"}
        resp = MagicMock()
        resp.event.message = True
        resp.parsed.auto.return_value = {
            "author": {"id": "1579902970408214704", "username": "thedragnova", "bot": False},
            "channel_id": "999888777",
            "guild_id": None,
            "content": "hey are you there?",
        }
        with patch("utility_controller.read_config", return_value={"token": "t1", "afk_enabled": "true", "afk_msg1": "", "prefix": "."}), \
             patch("utility_controller.AFK_COOLDOWNS", {}):
            utility_controller.on_message(resp, bot, "t1")

        bot.sendMessage.assert_called_once()
        sent_chan, sent_text = bot.sendMessage.call_args[0]
        self.assertEqual(sent_chan, "999888777")
        self.assertIn(sent_text, phrases)

        # listener_id=self,1579902970408214704 authorizes both bot self and thedragnova
        with patch("utils.read_config", return_value={"listener_id": "self,1579902970408214704"}):
            self.assertTrue(utils.is_authorized("1580094946373804120", bot_user_id="1580094946373804120"))
            self.assertTrue(utils.is_authorized("1579902970408214704", bot_user_id="1580094946373804120"))
            self.assertFalse(utils.is_authorized("999999999999", bot_user_id="1580094946373804120"))

        store = supabase.SupabaseStore(url="https://example.supabase.co", api_key="k", enabled=True)
        with patch("supabase.requests.post", return_value=SimpleNamespace(status_code=201, text="[]")) as p_mock:
            self.assertTrue(store.push_history_batch([{"name": "Pikachu", "status": "success"}]))
            p_mock.assert_called_once()

    def test_dashboard_addl_command_tracking_and_docker_render_setup(self):
        import commands
        import main
        import onnx_classifier
        import web_server

        bot = MagicMock()
        bot.sendMessage.return_value = SimpleNamespace(
            status_code=200,
            json=lambda: {"id": "777888999"},
            text='{"id":"777888999"}',
        )
        updater = MagicMock()

        # .dashboard and .dasbaord resolve Render / Render API / local URL dynamically in real time
        with patch.dict(os.environ, {"RENDER_EXTERNAL_URL": "https://runtime-service.example"}), \
             patch("commands.core_commands.read_config", return_value={"prefix": "."}):
            rec1 = commands.execute(".dashboard", ".", {"prefix": "."}, "tok", "1580095358518829067", "9", "ryu", bot, updater, message_id="111")
            rec2 = commands.execute(".dasbaord", ".", {"prefix": "."}, "tok", "1580095358518829067", "9", "ryu", bot, updater, message_id="112")
        self.assertIn("https://runtime-service.example", rec1["reply_preview"])
        self.assertIn("https://runtime-service.example", rec2["reply_preview"])
        self.assertEqual(rec1["reply_msg_id"], "777888999")

        # Live Render API lookup works when RENDER_API_KEY + RENDER_SERVICE_ID are provided
        web_server._RENDER_URL_CACHE = {"url": "", "ts": 0.0}
        with patch.dict(os.environ, {"RENDER_API_KEY": "rnd_key", "RENDER_SERVICE_ID": "srv_123"}, clear=False), \
             patch("requests.get", return_value=SimpleNamespace(status_code=200, json=lambda: {"serviceDetails": {"url": "https://live-fetched.onrender.com"}})):
            self.assertEqual(web_server.get_dashboard_url({}), "https://live-fetched.onrender.com")
        web_server._RENDER_URL_CACHE = {"url": "", "ts": 0.0}

        # Nonce patch generates unique nonces even within the same millisecond/second
        import utils
        nonces = {utils.generate_discord_nonce() for _ in range(50)}
        self.assertEqual(len(nonces), 50)

        # .addl appends UID and persists without duplicates
        with patch("commands.core_commands.write_config") as wc_mock, \
             patch("commands.core_commands.read_config", return_value={"listener_id": "self,1579902970408214704"}):
            rec_addl = commands.execute(".addl <@123456789012345678>", ".", {"prefix": "."}, "tok", "1580095358518829067", "9", "ryu", bot, updater, message_id="113")
        wc_mock.assert_called_with({"listener_id": "self,1579902970408214704,123456789012345678"})
        self.assertIn("123456789012345678", rec_addl["reply_preview"])

        # Secret masking in command tracker
        with patch("commands.core_commands.write_config"), \
             patch("commands.core_commands.read_config", return_value={"prefix": "."}):
            rec_hf = commands.execute(".hftoken hf_SecretRenderKey9999", ".", {"prefix": "."}, "tok", "1580095358518829067", "9", "ryu", bot, updater, message_id="114")
        self.assertNotIn("hf_SecretRenderKey9999", rec_hf["input_content"])
        self.assertGreaterEqual(len(commands.get_command_tracker(10)), 4)

        # Rate limit 429 retries once cleanly
        bot_429 = MagicMock()
        bot_429.sendMessage.side_effect = [
            SimpleNamespace(status_code=429, json=lambda: {"retry_after": 0.01}, text="rate limited"),
            SimpleNamespace(status_code=200, json=lambda: {"id": "999000111"}, text='{"id":"999000111"}'),
        ]
        rec_retry = commands.execute(".cid", ".", {"prefix": "."}, "tok", "1580095358518829067", "9", "ryu", bot_429, updater, message_id="115")
        self.assertEqual(bot_429.sendMessage.call_count, 2)
        self.assertEqual(rec_retry["reply_status"], 200)
        self.assertEqual(rec_retry["reply_msg_id"], "999000111")

        # Docker, Render YAML, and ENV config hydration checks
        with open(os.path.join(ROOT_DIR, "Dockerfile"), "r", encoding="utf-8") as f:
            df = f.read()
        self.assertIn("libgomp1", df)
        self.assertIn("/api/health", df)
        self.assertIn('["python", "-u", "main.py"]', df)
        self.assertIn("ensure_onnx_model", df)

        with open(os.path.join(ROOT_DIR, ".dockerignore"), "r", encoding="utf-8") as f:
            dignore = f.read()
        self.assertNotIn("*.onnx", dignore)

        with open(os.path.join(ROOT_DIR, "render.yaml"), "r", encoding="utf-8") as f:
            ry = f.read()
        self.assertNotIn("PROJECT DARK", ry)
        self.assertIn("DARK ZEUS", ry)
        self.assertIn("/api/health", ry)

        with tempfile.TemporaryDirectory() as tmp:
            cfg_file = os.path.join(tmp, "config.txt")
            main.ensure_default_config(cfg_file)
            with patch.dict(
                os.environ,
                {
                    "DISCORD_TOKEN": "tok_env_demo",
                    "POKEMON_CHANNEL": "1580095358518829067",
                    "LISTENER_ID": "self,1579902970408214704",
                    "RENDER_EXTERNAL_URL": "https://runtime-service.example",
                    "SUPABASE_URL": "https://env-only.supabase.co",
                    "SUPABASE_KEY": "sb_secret_env_only",
                },
                clear=False,
            ):
                hydrated = main.hydrate_config_from_env(cfg_file)
            self.assertEqual(hydrated["token"], "tok_env_demo")
            self.assertEqual(hydrated["dashboard_url"], "https://runtime-service.example")
            self.assertNotIn("supabase_url", hydrated)
            self.assertNotIn("supabase_key", hydrated)
            with open(cfg_file, "r", encoding="utf-8") as cf:
                cfg_txt = cf.read()
            self.assertNotIn("supabase_url", cfg_txt)
            self.assertNotIn("supabase_key", cfg_txt)

        self.assertTrue(onnx_classifier.ensure_onnx_model())

    def test_supabase_env_only_no_config_txt_required_and_cmd_setup(self):
        import main
        import setup_wizard
        import utils

        # When .env enables Supabase, config.txt is NOT required and ensure_default_config returns False
        utils.invalidate_remote_config_cache()
        fake_store = MagicMock()
        fake_store.is_configured.return_value = True
        fake_store.pull_config.return_value = {"token": "sb_tok", "prefix": ".", "pokemon_channel": "111"}
        with patch.dict(os.environ, {"SUPABASE_URL": "https://env.supabase.co", "SUPABASE_KEY": "sb_secret_k", "SUPABASE_ENABLED": "true"}), \
             patch("supabase.get_supabase_store", return_value=fake_store), \
             patch("supabase.run_async_sync", side_effect=lambda fn, *a, **kw: fn(*a, **kw)):
            self.assertFalse(main.ensure_default_config())
            loaded = utils.read_config()
            self.assertEqual(loaded["token"], "sb_tok")
            with tempfile.TemporaryDirectory() as tmp:
                with patch.object(utils, "BASE_DIR", tmp):
                    utils.write_config({"prefix": "!"})
                    self.assertFalse(os.path.exists(os.path.join(tmp, "config.txt")))
        utils.invalidate_remote_config_cache()

        # Verify CMD batch launcher & interactive setup wizard exist and cover non-Python installs + credentials
        bat_path = os.path.join(ROOT_DIR, "setup_and_run.bat")
        self.assertTrue(os.path.exists(bat_path))
        with open(bat_path, "r", encoding="utf-8") as f:
            bat = f.read()
        self.assertIn("winget install", bat)
        self.assertIn("python-3.12.8-amd64.exe", bat)
        self.assertIn("setup_wizard.py", bat)

        with tempfile.TemporaryDirectory() as tmp:
            env_f = os.path.join(tmp, ".env")
            setup_wizard.write_env_file({"SUPABASE_URL": "https://x.supabase.co", "SUPABASE_KEY": "sb_secret_x"}, path=env_f)
            parsed = setup_wizard.read_env_file(path=env_f)
            self.assertEqual(parsed["SUPABASE_URL"], "https://x.supabase.co")


if __name__ == "__main__":
    unittest.main()
