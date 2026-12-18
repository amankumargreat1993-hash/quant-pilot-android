import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import download_qwen_models as downloader


class FakeHub:
    def model_info(self, *args, **kwargs):
        return SimpleNamespace(siblings=[
            SimpleNamespace(rfilename=name, size=size, lfs=None)
            for name, size in downloader.FILES.items()
        ])


class QwenDownloadTests(unittest.TestCase):
    def test_validates_gguf_header_and_exact_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "model.gguf"
            path.write_bytes(b"GGUF" + b"x" * 20)
            downloader.validate_gguf(path, 10, 24)
            with self.assertRaisesRegex(RuntimeError, "metadata reports"):
                downloader.validate_gguf(path, 10, 25)

    def test_rejects_html_error_page_even_when_large_enough(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "model.gguf"
            path.write_bytes(b"<htm" + b"x" * 20)
            with self.assertRaisesRegex(RuntimeError, "GGUF header"):
                downloader.validate_gguf(path, 10)

    def test_resumable_hub_downloads_both_expected_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            calls = []
            def fake_download(*, repo_id, filename, revision, local_dir):
                calls.append((repo_id, filename, revision))
                path = Path(local_dir) / filename
                expected = downloader.FILES[filename]
                with path.open("wb") as stream:
                    stream.write(b"GGUF")
                    stream.truncate(expected)
                return str(path)
            outputs = downloader.download_models(Path(tmp), hf_api=FakeHub(), hub_download=fake_download, sleep=lambda _: None)
            self.assertEqual(len(outputs), 2)
            self.assertEqual(len(calls), 2)

    def test_integrity_failure_forces_fresh_download_on_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            calls = []
            first = {next(iter(downloader.FILES)): True}
            def fake_download(*, repo_id, filename, revision, local_dir, force_download=False):
                calls.append((filename, force_download))
                path = Path(local_dir) / filename
                expected = downloader.FILES[filename]
                if filename in first and first[filename]:
                    first[filename] = False
                    path.write_bytes(b"<htm" + b"x" * 40)
                else:
                    with path.open("wb") as stream:
                        stream.write(b"GGUF")
                        stream.truncate(expected)
                return str(path)
            outputs = downloader.download_models(Path(tmp), hf_api=FakeHub(), hub_download=fake_download, sleep=lambda _: None)
            self.assertEqual(len(outputs), 2)
            filename = next(iter(downloader.FILES))
            self.assertIn((filename, True), calls)

    def test_retries_without_deleting_partial_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            attempts = []
            def fake_download(*, repo_id, filename, revision, local_dir):
                attempts.append(filename)
                path = Path(local_dir) / filename
                if len(attempts) == 1:
                    path.write_bytes(b"GGUFpartial")
                    raise OSError("connection reset")
                with path.open("wb") as stream:
                    stream.write(b"GGUF")
                    stream.truncate(downloader.FILES[filename])
                return str(path)
            outputs = downloader.download_models(Path(tmp), hf_api=FakeHub(), hub_download=fake_download, sleep=lambda _: None)
            self.assertEqual(len(outputs), 2)
            self.assertGreaterEqual(attempts.count(next(iter(downloader.FILES))), 2)


if __name__ == "__main__":
    unittest.main()
