import sys
import unittest
from email.message import EmailMessage
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from archive_miaoxiang_email import ARCHIVE_FILENAME, body_text, share_link

class MiaoxiangEmailTests(unittest.TestCase):
    def test_archive_filename_standard(self):
        self.assertEqual(ARCHIVE_FILENAME, "miaoxiang_cn_overnight.md")

    def test_plain_body_and_link(self):
        msg=EmailMessage()
        msg.set_content("邮件正文\nhttps://ai.eastmoney.com/workShare?shareId=abc123")
        self.assertIn("邮件正文",body_text(msg))
        self.assertEqual(share_link(msg),"https://ai.eastmoney.com/workShare?shareId=abc123")

    def test_html_body_and_link(self):
        msg=EmailMessage()
        msg.set_content("<html><body><p>邮件正文</p><a href='https://ai.eastmoney.com/workShare?shareId=xyz'>打开</a></body></html>",subtype="html")
        self.assertIn("邮件正文",body_text(msg))
        self.assertEqual(share_link(msg),"https://ai.eastmoney.com/workShare?shareId=xyz")

    def test_ignores_other_hosts(self):
        msg=EmailMessage()
        msg.set_content("https://example.com/workShare?shareId=no")
        self.assertEqual(share_link(msg),"")

if __name__=="__main__": unittest.main()
