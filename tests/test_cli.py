"""Tests for bin/omarchy-keycheck: the hotkey setting, the generated Lua, apply with rollback, uninstall."""
import importlib.machinery, importlib.util, json, os, shutil, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "bin", "omarchy-keycheck")
LUA = shutil.which("luajit") or shutil.which("lua")


def load(env):
    os.environ.update(env)
    loader = importlib.machinery.SourceFileLoader("okc", SCRIPT)
    spec = importlib.util.spec_from_loader("okc", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.hypr = os.path.join(self.tmp, "hypr")
        os.makedirs(self.hypr)
        self.bindings = os.path.join(self.hypr, "bindings.lua")
        open(self.bindings, "w").write("-- user bindings\no.bind('SUPER + X', 'x', 'true')\n")
        self.env = {
            "OMARCHY_KEYCHECK_SETTINGS": os.path.join(self.tmp, "keycheck", "settings.json"),
            "OMARCHY_KEYCHECK_LUA": os.path.join(self.hypr, "keycheck.lua"),
            "OMARCHY_KEYCHECK_BINDINGS_LUA": self.bindings,
            "XDG_STATE_HOME": os.path.join(self.tmp, "state"),
            "XDG_CONFIG_HOME": self.tmp,
            "HOME": self.tmp,
        }
        self.ok = load(self.env)

    def settings(self, text):
        os.makedirs(os.path.dirname(self.env["OMARCHY_KEYCHECK_SETTINGS"]), exist_ok=True)
        open(self.env["OMARCHY_KEYCHECK_SETTINGS"], "w").write(text)


class Chords(Base):
    def test_normalize(self):
        n = self.ok.normalize_keys
        self.assertEqual(n("super alt + t"), "SUPER ALT + T")
        self.assertEqual(n("ctrl super + k"), "SUPER CTRL + K")
        self.assertEqual(n("SUPER + XF86LaunchA"), "SUPER + XF86LaunchA")
        self.assertIsNone(n("k"), "a hotkey on a plain key would break typing")
        self.assertIsNone(n("nonsense +"))
        self.assertIsNone(n(""))

    def test_hypr_keys(self):
        self.assertEqual(self.ok.hypr_keys("SUPER SHIFT + K"), "SUPER + SHIFT + K")
        self.assertEqual(self.ok.hypr_keys("SUPER + ."), "SUPER + period")


class Settings(Base):
    def test_default(self):
        self.assertEqual(self.ok.read_keys(), ("SUPER SHIFT + K", ""))

    def test_a_choice_is_kept(self):
        self.settings('{"keys": "super ctrl + c"}')
        self.assertEqual(self.ok.read_keys(), ("SUPER CTRL + C", ""))

    def test_a_bad_file_falls_back_and_says_so(self):
        for text in ("not json", '{"keys": "k"}', "[]"):
            self.settings(text)
            keys, problem = self.ok.read_keys()
            self.assertEqual(keys, "SUPER SHIFT + K")
            self.assertTrue(problem, text)


class GeneratedLua(Base):
    def test_content(self):
        text = self.ok.to_lua("SUPER SHIFT + K")
        self.assertIn('bind("SUPER + SHIFT + K", "Key checker", { panel = "io.github.yinon-mitin.keycheck" }', text)
        self.assertIn("omarchy-shell shell toggle 'io.github.yinon-mitin.keycheck'", text)
        self.assertIn('hl.define_submap("keycheck_capture"', text)
        self.assertNotIn("os.exit", text)

    @unittest.skipUnless(LUA, "no Lua interpreter")
    def test_lua_runs_with_and_without_omarchy_helpers(self):
        fake = ('local calls = {}\n'
                'hl = { define_submap = function(n, f) f(); calls[#calls+1] = "submap " .. n end,\n'
                '  bind = function(k) calls[#calls+1] = "hl.bind " .. k end, unbind = function() end,\n'
                '  dispatch = function() end, dsp = { submap = function() end, exec_cmd = function() end } }\n'
                '@HELPERS@\ndofile("@PATH@")\nfor _, c in ipairs(calls) do print(c) end\n')
        path = os.path.join(self.tmp, "gen.lua")
        open(path, "w").write(self.ok.to_lua("SUPER SHIFT + K"))
        out = subprocess.run([LUA, "-e", fake.replace("@HELPERS@", "").replace("@PATH@", path)], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("submap keycheck_capture", out.stdout)
        self.assertIn("hl.bind SUPER + SHIFT + K", out.stdout)
        broken = "o = { bind = function() error('helper changed') end }"
        out = subprocess.run([LUA, "-e", fake.replace("@HELPERS@", broken).replace("@PATH@", path)], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("hl.bind SUPER + SHIFT + K", out.stdout, "the hl.bind fallback takes over")


class Apply(Base):
    def cli(self, *args, errors=""):
        bin_dir = os.path.join(self.tmp, "bin")
        os.makedirs(bin_dir, exist_ok=True)
        marker = os.path.join(self.tmp, "reloads")
        path = os.path.join(bin_dir, "hyprctl")
        open(path, "w").write("#!/bin/sh\n[ \"$1\" = reload ] && echo r >> %s\n[ \"$1\" = configerrors ] && cat %s\nexit 0\n" % (marker, os.path.join(self.tmp, "errors")))
        open(os.path.join(self.tmp, "errors"), "w").write(errors)
        os.chmod(path, 0o755)
        env = dict(os.environ, **self.env, PATH=bin_dir + ":" + os.environ["PATH"], HYPRLAND_INSTANCE_SIGNATURE="test")
        return subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True, env=env), marker

    def test_apply_writes_everything_and_reloads(self):
        r, marker = self.cli("apply", "--json")
        self.assertTrue(json.loads(r.stdout)["ok"], r.stdout)
        self.assertTrue(os.path.exists(self.env["OMARCHY_KEYCHECK_LUA"]))
        text = open(self.bindings).read()
        self.assertIn("hypr.keycheck", text)
        self.assertIn("o.bind('SUPER + X'", text, "the user's own bindings are untouched")
        self.assertTrue(os.path.exists(marker))

    def test_the_require_line_is_added_once(self):
        for _ in range(2):
            self.cli("apply", "--json")
        self.assertEqual(open(self.bindings).read().count("hypr.keycheck"), 1)

    def test_rejected_config_rolls_back(self):
        self.cli("apply", "--json")
        good = open(self.env["OMARCHY_KEYCHECK_LUA"]).read()
        self.settings('{"keys": "SUPER CTRL + C"}')
        r, _ = self.cli("apply", "--json", errors="config error: bad")
        out = json.loads(r.stdout)
        self.assertFalse(out["ok"])
        self.assertIn("rolled back to the previous bindings", out["errors"])
        self.assertEqual(open(self.env["OMARCHY_KEYCHECK_LUA"]).read(), good)

    def test_uninstall_removes_only_what_it_added(self):
        self.cli("apply", "--json")
        hook_dir = os.path.join(self.tmp, "omarchy", "hooks", "post-update.d")
        os.makedirs(hook_dir)
        for name in ("yinon-keycheck", "other-hook"):
            open(os.path.join(hook_dir, name), "w").write("#!/bin/sh\n")
        r, _ = self.cli("uninstall")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(os.path.exists(self.env["OMARCHY_KEYCHECK_LUA"]))
        self.assertNotIn("keycheck", open(self.bindings).read())
        self.assertIn("o.bind('SUPER + X'", open(self.bindings).read())
        self.assertFalse(os.path.exists(os.path.join(hook_dir, "yinon-keycheck")))
        self.assertTrue(os.path.exists(os.path.join(hook_dir, "other-hook")))


if __name__ == "__main__":
    unittest.main()
