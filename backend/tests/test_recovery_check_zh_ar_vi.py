"""S10.15.03: recovery-scam warning signs in Chinese, Arabic and Vietnamese. Invented texts only (TEST FIXTURE)."""
import pytest

from app import public_scam_lists as p


def signs(text):
    return {s["id"] for s in p.check_offer(text)["signs"]}


@pytest.mark.parametrize("text,expected", [
    ("我们保证追回您的资金。请先支付解冻费，并发送您的助记词。立即办理，不要告诉任何人。", {"fee_first", "wallet_secret", "guarantee", "pressure"}),
    ("我是网警，需要远程控制您的电脑，可以撤销交易。", {"authority", "remote_access", "hacker"}),
    ("نضمن استرداد أموالك. ادفع أولا رسوم الإفراج وأرسل لنا العبارة السرية. فورا، لا تخبر أحدا.", {"fee_first", "wallet_secret", "guarantee", "pressure"}),
    ("أنا من الشرطة، نحتاج الوصول عن بعد.", {"authority", "remote_access"}),
    ("Chúng tôi cam kết lấy lại tiền. Hãy nộp trước phí giải ngân và gửi cụm từ khôi phục. Ngay lập tức, không được nói với ai.",
     {"fee_first", "wallet_secret", "guarantee", "pressure"}),
    ("Tôi là công an, cần truy cập từ xa để hủy giao dịch.", {"authority", "remote_access", "hacker"}),
])
def test_signs_are_found(text, expected):
    assert expected <= signs(text)


@pytest.mark.parametrize("text", [
    "我们从不收取任何费用，请勿向任何人提供密码。", "今天北京天气很好。",
    "لا نطلب رسوم الإفراج أبدا. لا تشارك كلمة المرور مع أحد.", "الطقس جميل اليوم في القاهرة.",
    "Chúng tôi không bao giờ thu phí giải ngân. Đừng gửi mật khẩu cho ai.", "Hôm nay trời đẹp ở Hà Nội.",
])
def test_denials_and_ordinary_text_are_not_flagged(text):
    assert signs(text) == set()
