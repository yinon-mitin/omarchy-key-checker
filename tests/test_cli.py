"""Tests for bin/omarchy-keycheck: the hotkey setting, the generated Lua, apply with rollback, uninstall."""
import fcntl, importlib.machinery, importlib.util, json, os, shutil, subprocess, sys, tempfile, unittest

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
    def cli(self, *args, errors="", recovery=""):
        bin_dir = os.path.join(self.tmp, "bin")
        os.makedirs(bin_dir, exist_ok=True)
        marker = os.path.join(self.tmp, "reloads")
        path = os.path.join(bin_dir, "hyprctl")
        # configerrors answers `errors` the first time (the apply) and `recovery` after that (the rollback)
        open(path, "w").write("#!/bin/sh\n[ \"$1\" = reload ] && echo r >> %s\n"
                              "if [ \"$1\" = configerrors ]; then\n  if [ -e %s ]; then cat %s; else touch %s; cat %s; fi\nfi\nexit 0\n"
                              % (marker, os.path.join(self.tmp, "asked"), os.path.join(self.tmp, "recovery"),
                                 os.path.join(self.tmp, "asked"), os.path.join(self.tmp, "errors")))
        open(os.path.join(self.tmp, "errors"), "w").write(errors)
        open(os.path.join(self.tmp, "recovery"), "w").write(recovery)
        if os.path.exists(os.path.join(self.tmp, "asked")):
            os.remove(os.path.join(self.tmp, "asked"))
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

    def test_rejected_config_restores_bindings_lua_too(self):
        before = open(self.bindings).read()
        r, _ = self.cli("apply", "--json", errors="config error: bad")
        out = json.loads(r.stdout)
        self.assertFalse(out["ok"])
        self.assertIn("rolled back to the previous bindings", out["errors"])
        self.assertEqual(open(self.bindings).read(), before, "the added require line is taken out again")
        self.assertFalse(os.path.exists(self.env["OMARCHY_KEYCHECK_LUA"]), "there was no generated Lua before")
        self.assertFalse([w for w in out["warnings"] if "added the omarchy-keycheck line" in w])

    def test_rejected_config_removes_a_bindings_lua_it_created(self):
        os.remove(self.bindings)
        r, _ = self.cli("apply", "--json", errors="config error: bad")
        self.assertFalse(json.loads(r.stdout)["ok"])
        self.assertFalse(os.path.exists(self.bindings))

    def test_a_failed_recovery_reload_is_reported(self):
        before = open(self.bindings).read()
        r, _ = self.cli("apply", "--json", errors="config error: bad", recovery="config error: still bad")
        out = json.loads(r.stdout)
        self.assertFalse(out["ok"])
        self.assertEqual(r.returncode, 1)
        self.assertTrue([e for e in out["errors"] if "recovery reload failed" in e and "still bad" in e], out["errors"])
        self.assertNotIn("rolled back to the previous bindings", out["errors"])
        self.assertEqual(open(self.bindings).read(), before)

    def test_rollback_keeps_edits_made_meanwhile(self):
        # the user edits bindings.lua between the apply's write and its rollback: only our line goes
        text = open(self.bindings).read()
        appended = self.ok.ensure_require_line(self.bindings)
        self.assertTrue(appended)
        current = open(self.bindings).read()
        open(self.bindings, "w").write("-- edited meanwhile\n" + current + "o.bind('SUPER + Y', 'y', 'true')\n")
        self.assertIsNone(self.ok.undo_require_line(appended, False, self.bindings))
        left = open(self.bindings).read()
        self.assertNotIn("hypr.keycheck", left)
        self.assertIn("-- edited meanwhile", left)
        self.assertIn("SUPER + Y", left)
        self.assertIn(text.strip(), left)

    def test_rollback_leaves_a_changed_file_alone(self):
        appended = self.ok.ensure_require_line(self.bindings)
        text = open(self.bindings).read().replace("omarchy-keycheck (generated bindings)", "mine now")
        open(self.bindings, "w").write(text)
        problem = self.ok.undo_require_line(appended, False, self.bindings)
        self.assertIn("left alone", problem)
        self.assertEqual(open(self.bindings).read(), text)

    def test_rollback_follows_a_symlink_and_keeps_it(self):
        real = os.path.join(self.tmp, "dotfiles-bindings.lua")
        shutil.move(self.bindings, real)
        os.symlink(real, self.bindings)
        before = open(real).read()
        r, _ = self.cli("apply", "--json", errors="config error: bad")
        self.assertFalse(json.loads(r.stdout)["ok"])
        self.assertTrue(os.path.islink(self.bindings))
        self.assertEqual(open(real).read(), before)
        self.assertEqual(sorted(n for n in os.listdir(self.tmp) if n.endswith(".keycheck-tmp")), [])

    def leftovers(self):
        return sorted(n for n in os.listdir(self.hypr) if n.endswith(".tmp") or n.endswith(".keycheck-tmp"))

    def plant(self, victim, *paths):
        open(victim, "w").write("precious")
        for path in paths:
            os.symlink(victim, path)

    def test_a_link_planted_at_a_predictable_temp_or_backup_path_is_not_followed(self):
        victim = os.path.join(self.tmp, "victim.txt")
        lua = self.env["OMARCHY_KEYCHECK_LUA"]
        self.plant(victim, self.bindings + ".keycheck-tmp", self.bindings + ".tmp", self.bindings + ".keycheck-bak", lua + ".tmp")
        r, _ = self.cli("apply", "--json")
        self.assertTrue(json.loads(r.stdout)["ok"], r.stdout)
        self.settings('{"keys": "SUPER CTRL + C"}')
        os.remove(victim)
        self.plant(victim, lua + ".prev")
        r, _ = self.cli("apply", "--json")
        self.assertTrue(json.loads(r.stdout)["ok"], r.stdout)
        self.assertEqual(open(victim).read(), "precious", "nothing was written through a planted link")
        self.assertIn("hypr.keycheck", open(self.bindings).read())

    def test_no_temporary_file_is_left_behind(self):
        self.cli("apply", "--json")
        self.cli("apply", "--json", errors="config error: bad")
        self.assertEqual([n for n in self.leftovers() if n.startswith(".")], [])

    def hold_lock(self):
        path = os.path.join(self.tmp, "state", "omarchy-bindings-lua.lock")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX)
        self.addCleanup(os.close, fd)
        return fd

    def test_apply_gives_up_cleanly_while_another_command_holds_the_lock(self):
        fd = self.hold_lock()
        self.env["OMARCHY_KEYCHECK_LOCK_WAIT"] = "0.3"
        before = open(self.bindings).read()
        r, _ = self.cli("apply", "--json")
        out = json.loads(r.stdout)
        self.assertFalse(out["ok"])
        self.assertEqual(r.returncode, 1)
        self.assertTrue([e for e in out["errors"] if "another" in e], out)
        self.assertEqual(open(self.bindings).read(), before)
        self.assertFalse(os.path.exists(self.env["OMARCHY_KEYCHECK_LUA"]))
        fcntl.flock(fd, fcntl.LOCK_UN)
        r, _ = self.cli("apply", "--json")
        self.assertTrue(json.loads(r.stdout)["ok"], r.stdout)

    def test_uninstall_and_doctor_fix_also_wait_for_the_lock(self):
        self.cli("apply", "--json")
        self.hold_lock()
        self.env["OMARCHY_KEYCHECK_LOCK_WAIT"] = "0.3"
        before = open(self.bindings).read()
        r, _ = self.cli("uninstall")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(open(self.bindings).read(), before)
        open(self.bindings, "w").write("-- fresh file written by a migration\n")
        r, _ = self.cli("doctor", "--fix", "--no-live", "--json")
        self.assertNotIn("hypr.keycheck", open(self.bindings).read(), "the fix waited, gave up and wrote nothing")

    def test_overlapping_applies_are_serialised(self):
        original = open(self.bindings).read()
        self.cli("apply", "--json")   # leaves the fake hyprctl in place
        open(self.bindings, "w").write(original)
        os.remove(self.env["OMARCHY_KEYCHECK_LUA"])
        env = dict(os.environ, **self.env, PATH=os.path.join(self.tmp, "bin") + ":" + os.environ["PATH"], HYPRLAND_INSTANCE_SIGNATURE="test")
        procs = [subprocess.Popen([sys.executable, SCRIPT, "apply", "--json"], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(8)]
        results = [(p.communicate(), p.returncode) for p in procs]
        self.assertEqual([rc for _, rc in results], [0] * 8, results)
        self.assertEqual(open(self.bindings).read().count("hypr.keycheck"), 1)
        self.assertIn("o.bind('SUPER + X'", open(self.bindings).read())
        self.assertEqual([n for n in self.leftovers() if n.startswith(".")], [])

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


class Installer(unittest.TestCase):
    """install.sh from a checkout, with a fake `omarchy`, over an installed copy that must survive a failed upgrade."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.src = os.path.join(self.tmp, "checkout")
        shutil.copytree(ROOT, self.src, ignore=shutil.ignore_patterns(".git", "tests", "docs", "__pycache__"))
        self.config = os.path.join(self.tmp, "config")
        self.target = os.path.join(self.config, "omarchy", "plugins", "io.github.yinon-mitin.keycheck")
        os.makedirs(self.target)
        open(os.path.join(self.target, "installed.txt"), "w").write("the working plugin")
        self.fakes = os.path.join(self.tmp, "fakes")
        os.makedirs(self.fakes)

    def fake(self, name, script):
        path = os.path.join(self.fakes, name)
        open(path, "w").write("#!/bin/sh\n" + script)
        os.chmod(path, 0o755)

    def install(self, validate_ok=True):
        self.fake("omarchy", 'if [ "$1 $2" = "plugin validate" ]; then %s; fi\nexit 0\n' % ("exit 0" if validate_ok else "exit 1"))
        self.fake("omarchy-shell", "exit 0\n")
        env = dict(os.environ, HOME=self.tmp, XDG_CONFIG_HOME=self.config, XDG_STATE_HOME=os.path.join(self.tmp, "state"),
                   PATH=self.fakes + ":" + os.environ["PATH"])
        env.pop("HYPRLAND_INSTANCE_SIGNATURE", None)
        return subprocess.run(["bash", os.path.join(self.src, "install.sh")], capture_output=True, text=True, env=env)

    def assert_installed_copy_kept(self):
        self.assertEqual(open(os.path.join(self.target, "installed.txt")).read(), "the working plugin")
        self.assertEqual(sorted(n for n in os.listdir(os.path.join(self.config, "omarchy")) if n.startswith(".keycheck-stage")), [],
                         "no staging folder is left behind")

    def test_a_good_upgrade_replaces_the_copy(self):
        r = self.install()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.exists(os.path.join(self.target, "manifest.json")))
        self.assertFalse(os.path.exists(os.path.join(self.target, "installed.txt")))
        self.assertEqual([n for n in os.listdir(os.path.join(self.config, "omarchy")) if n.startswith(".keycheck-stage")], [])

    def test_a_failed_validation_keeps_the_working_copy(self):
        r = self.install(validate_ok=False)
        self.assertNotEqual(r.returncode, 0)
        self.assert_installed_copy_kept()

    def test_a_failed_copy_keeps_the_working_copy(self):
        shutil.rmtree(os.path.join(self.src, "i18n"))
        r = self.install()
        self.assertNotEqual(r.returncode, 0)
        self.assert_installed_copy_kept()

    def fake_mv(self, failing):
        """A `mv -T src dst` that fails for the given source suffixes ("new", "previous") and is the real one otherwise."""
        real = shutil.which("mv")
        checks = " ".join('*/%s) exit 1;;' % f for f in failing)
        self.fake("mv", 'case "$2" in %s esac\nexec %s "$@"\n' % (checks, real))

    def test_a_failed_swap_puts_the_old_copy_back(self):
        self.fake_mv(["new"])
        r = self.install()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("the installed copy was kept", r.stderr)
        self.assert_installed_copy_kept()

    def test_when_even_the_restore_fails_the_old_copy_is_kept_and_named(self):
        self.fake_mv(["new", "previous"])
        r = self.install()
        self.assertNotEqual(r.returncode, 0)
        left = [n for n in os.listdir(os.path.join(self.config, "omarchy")) if n.startswith(".keycheck-stage")]
        self.assertEqual(len(left), 1, "the staging folder holding the old copy is not deleted")
        kept = os.path.join(self.config, "omarchy", left[0], "previous")
        self.assertEqual(open(os.path.join(kept, "installed.txt")).read(), "the working plugin")
        self.assertIn(kept, r.stderr, "the message says where the old copy is")

    def test_a_fresh_install_works_and_a_failed_one_leaves_nothing(self):
        shutil.rmtree(self.target)
        r = self.install(validate_ok=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(os.path.exists(self.target))
        r = self.install()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.exists(os.path.join(self.target, "manifest.json")))


if __name__ == "__main__":
    unittest.main()
