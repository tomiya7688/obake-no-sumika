import re
import unittest
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
WORKFLOW = PROJECT_DIR / ".github" / "workflows" / "release-artifacts.yml"
# uses: の参照は「@」の後に40桁の小文字16進 SHA で固定する。
SHA_PIN = re.compile(r"@[0-9a-f]{40}(?:\s|$)")


# 責務: 配布 zip の公開・真正性の確認を担う workflow の構成を、テキストとして検査する。
# 処理: 読み込んだ workflow から、トリガー・権限・検証手順・禁止語・SHA 固定を確認する。
# 引数: []
# 戻り値: []
# 補足:
#   - PyYAML に依存しない。yaml が無い環境でも動く。
#   - 検査は文字列の照合なので、構造が大きく変わった時は本テストも直す。
class ReleaseWorkflowTests(unittest.TestCase):
    # 責務: workflow の本文を1回だけ読み込み、各テストで共有する。
    # 処理: setUp で UTF-8 として読む。
    # 引数: []
    # 戻り値: []
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")
        self.lines = self.text.splitlines()

    # 責務: on: ブロックの中身（インデントされた行）を取り出す。
    # 処理: "on:" から次のトップレベルのキーまでの行を集める。
    # 引数: []
    # 戻り値: [str] on: 配下の行
    def trigger_block(self):
        block = []
        inside = False
        for line in self.lines:
            if line.startswith("on:"):
                inside = True
                continue
            if inside and line and not line.startswith((" ", "\t", "#")):
                break
            if inside:
                block.append(line)
        return block

    def test_triggers_are_only_release_tags_and_manual_run(self):
        block = "\n".join(self.trigger_block())
        self.assertNotIn("pull_request", block)
        self.assertNotIn("branches", block)
        self.assertRegex(block, r"(?m)^\s+push:")
        self.assertRegex(block, r'(?m)^\s+-\s+"v\*"\s*$')
        self.assertRegex(block, r"(?m)^\s+workflow_dispatch:")

    def test_permissions_default_to_read_and_job_grants_attestation(self):
        top = re.search(r"(?m)^permissions:\n((?:[ \t]+.*\n?)+)", self.text)
        assert top is not None
        self.assertRegex(top.group(1), r"contents:\s*read")
        self.assertRegex(self.text, r"id-token:\s*write")
        self.assertRegex(self.text, r"attestations:\s*write")

    def test_attestation_is_created_and_verified(self):
        self.assertIn("actions/attest-build-provenance@", self.text)
        self.assertRegex(self.text, r"gh attestation verify\s+\"\$file\"")
        self.assertRegex(self.text, r"GH_TOKEN:\s*\$\{\{\s*github\.token\s*\}\}")

    def test_release_is_not_published(self):
        for forbidden in (
            "gh release",
            "softprops/action-gh-release",
            "create-release",
            "git tag",
            "git push --tags",
        ):
            self.assertNotIn(forbidden, self.text, forbidden)

    def test_every_uses_reference_is_pinned_to_commit_sha(self):
        uses_lines = [line for line in self.lines if re.match(r"\s*(-\s+)?uses:\s", line)]
        self.assertTrue(uses_lines)
        for line in uses_lines:
            self.assertRegex(line, SHA_PIN, line)

    def test_sha256sums_are_checked_by_exit_code(self):
        self.assertRegex(self.text, r"sha256sum\s+-c\s+SHA256SUMS")

    def test_runs_are_serialized_per_ref_and_never_cancelled(self):
        self.assertRegex(
            self.text,
            r"group:\s*release-artifacts-\$\{\{\s*github\.ref\s*\}\}-\$\{\{\s*github\.sha\s*\}\}",
        )
        self.assertRegex(self.text, r"cancel-in-progress:\s*false")

    def test_every_step_has_a_japanese_name(self):
        names = [line for line in self.lines if re.match(r"\s*- name:", line)]
        self.assertTrue(names)
        for line in names:
            self.assertRegex(line, r"[぀-ヿ一-鿿]", line)


if __name__ == "__main__":
    unittest.main()
