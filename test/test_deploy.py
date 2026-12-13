"""Exercise release preparation with local Git repositories and a fake builder."""

import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'bin' / 'deploy'
BUILD_STOP = 73


class DeployGitRemoteTests(unittest.TestCase):
    def test_fetches_release_tag_from_github_by_default(self):
        self.check_release_fetch('github')

    def test_fetches_release_tag_from_explicit_remote(self):
        self.check_release_fetch('upstream', remote_override='upstream')

    def check_release_fetch(self, remote_name, *, remote_override=None):
        with tempfile.TemporaryDirectory(prefix='abies-deploy-test-') as temp_dir:
            root = Path(temp_dir)
            upstream = root / 'upstream'
            checkout = root / 'checkout'
            upstream.mkdir()

            def git(repo, *args):
                return subprocess.run(
                    ['git', '-C', str(repo), *args],
                    check=True, capture_output=True, text=True,
                )

            git(upstream, 'init', '-b', 'main')
            git(upstream, 'config', 'user.name', 'Deploy Test')
            git(upstream, 'config', 'user.email', 'deploy@example.invalid')
            git(upstream, 'config', 'commit.gpgsign', 'false')
            (upstream / '.gitignore').write_text((ROOT / '.gitignore').read_text())
            (upstream / 'bin').mkdir()
            (upstream / 'compose').mkdir()
            (upstream / 'compose' / '.env.prod.example').touch()
            branding = upstream / 'bin' / 'sync-branding'
            branding.write_text('#!/usr/bin/env bash\nexit 0\n')
            branding.chmod(0o755)
            marker = upstream / 'release.txt'
            marker.write_text('original checkout')
            git(upstream, 'add', '.')
            git(upstream, 'commit', '-m', 'Initial application')
            git(upstream, 'clone', '--no-tags', '--origin', remote_name,
                str(upstream), str(checkout))

            # Publish a release that the checkout has not fetched yet.
            marker.write_text('fetched release')
            git(upstream, 'commit', '-am', 'Release application')
            git(upstream, '-c', 'tag.gpgsign=false', 'tag', '-a',
                'abies-test-release', '-m', 'Test release')
            # Local settings and nested worktrees must leave the checkout clean.
            (checkout / 'compose' / '.env.prod').write_text('ABIES_INSTANCE=prod\n')
            (checkout / 'compose' / '.env.satellite').touch()
            (checkout / '.worktrees' / 'map').mkdir(parents=True)
            (checkout / '.worktrees' / 'map' / 'manage.py').touch()

            # Stop at the first build command, before any deployment operation.
            fake_bin = root / 'bin'
            fake_bin.mkdir()
            builder = fake_bin / 'docker-compose'
            builder.write_text(
                '#!/usr/bin/env bash\n'
                f'exec {shlex.quote(sys.executable)} -c '
                + shlex.quote(
                    'import json, os, pathlib, sys; '
                    'print(json.dumps({'
                    '"args": sys.argv[1:], '
                    '"version": os.environ.get("ABIES_VERSION"), '
                    '"env": pathlib.Path("compose/.env.prod").read_text(), '
                    '"source": pathlib.Path("release.txt").read_text()})); '
                    f'sys.exit({BUILD_STOP})'
                ) + ' "$@"\n'
            )
            builder.chmod(0o755)
            env = dict(os.environ, PATH=f'{fake_bin}{os.pathsep}{os.environ["PATH"]}')
            env.pop('ABIES_GIT_REMOTE', None)
            if remote_override is not None:
                env['ABIES_GIT_REMOTE'] = remote_override

            result = subprocess.run(
                ['bash', str(SCRIPT), 'prod', 'abies-test-release'],
                cwd=checkout, env=env, capture_output=True, text=True,
            )

            self.assertEqual(result.returncode, BUILD_STOP, result.stderr)
            build = json.loads(result.stdout.splitlines()[-1])
            self.assertEqual(build['args'][-1], 'build')
            self.assertEqual(build['version'], 'abies-test-release')
            self.assertEqual(build['source'], 'fetched release')
            self.assertEqual(build['env'], 'ABIES_INSTANCE=prod\n')
            self.assertNotIn('==> pre-deploy backup', result.stdout)


class DataTransferTests(unittest.TestCase):
    def test_sync_requires_a_destination_before_reading_local_data(self):
        for target in ('sync-canonical', 'sync-satellite', 'sync-map-context'):
            with self.subTest(target=target), tempfile.TemporaryDirectory() as work:
                result = subprocess.run(
                    ['make', '-f', ROOT / 'Makefile', target, 'INSTANCE=dev', 'REMOTE='],
                    cwd=work, capture_output=True, text=True,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('REMOTE', result.stderr)

    def test_sync_uses_explicit_ssh_destination(self):
        for settings, address in [
            (['REMOTE_HOST=forest', 'REMOTE_USER='], 'forest'),
            (['REMOTE_HOST=forest', 'REMOTE_USER=operator'], 'operator@forest'),
            (['REMOTE=other@forest', 'REMOTE_HOST=elsewhere'], 'other@forest'),
        ]:
            with self.subTest(settings=settings):
                result = subprocess.run(
                    ['make', '-n', 'sync-canonical', 'INSTANCE=dev', *settings],
                    cwd=ROOT, env={k: v for k, v in os.environ.items() if k != 'REMOTE'},
                    check=True, capture_output=True, text=True,
                )
                self.assertIn(f'ssh "{address}"', result.stdout)
                self.assertIn(f'"{address}:/var/lib/abies-dev/data/canonical/"', result.stdout)
