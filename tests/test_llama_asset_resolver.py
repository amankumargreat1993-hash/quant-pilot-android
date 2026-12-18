import unittest

from resolve_llama_asset import select_asset


class LlamaAssetResolverTests(unittest.TestCase):
    def test_skips_stable_latest_without_platform_binary_and_finds_nightly_asset(self):
        releases = [
            {
                "tag_name": "v1.2.0",
                "published_at": "2026-12-16T10:52:54Z",
                "assets": [{"name": "nightly-tag.txt", "size": 7, "browser_download_url": "https://github.com/ggml-org/llama.cpp/releases/download/v1.2.0/nightly-tag.txt"}],
            },
            {
                "tag_name": "b13414",
                "published_at": "2026-12-17T11:39:00Z",
                "assets": [{
                    "name": "llama-b13414-bin-win-cpu-x64.zip",
                    "size": 120_000_000,
                    "browser_download_url": "https://github.com/ggml-org/llama.cpp/releases/download/b13414/llama-b13414-bin-win-cpu-x64.zip",
                }],
            },
        ]
        result = select_asset(releases)
        self.assertEqual(result["tag"], "b13414")
        self.assertEqual(result["name"], "llama-b13414-bin-win-cpu-x64.zip")
        self.assertTrue(result["url"].endswith("/llama-b13414-bin-win-cpu-x64.zip"))

    def test_chooses_newest_matching_release(self):
        def item(tag, date):
            return {"tag_name": tag, "published_at": date, "assets": [{
                "name": f"llama-{tag}-bin-win-cpu-x64.zip", "size": 30_000_000,
                "browser_download_url": f"https://github.com/ggml-org/llama.cpp/releases/download/{tag}/llama-{tag}-bin-win-cpu-x64.zip",
            }]}
        result = select_asset([item("b12000", "2026-01-01T00:00:00Z"), item("b13414", "2026-12-17T00:00:00Z")])
        self.assertEqual(result["tag"], "b13414")

    def test_rejects_small_untrusted_or_wrong_arch_assets(self):
        releases = [{"tag_name": "b12345", "published_at": "2026-01-01T00:00:00Z", "assets": [
            {"name": "llama-b12345-bin-win-cpu-x64.zip", "size": 7, "browser_download_url": "https://github.com/ggml-org/llama.cpp/releases/download/b12345/llama-b12345-bin-win-cpu-x64.zip"},
            {"name": "llama-b12345-bin-win-cpu-arm64.zip", "size": 30_000_000, "browser_download_url": "https://github.com/ggml-org/llama.cpp/releases/download/b12345/llama-b12345-bin-win-cpu-arm64.zip"},
            {"name": "llama-b12345-bin-win-cpu-x64.zip", "size": 30_000_000, "browser_download_url": "https://example.com/malicious.zip"},
        ]}]
        self.assertIsNone(select_asset(releases))

    def test_empty_release_list_returns_none(self):
        self.assertIsNone(select_asset([]))


if __name__ == "__main__":
    unittest.main()
