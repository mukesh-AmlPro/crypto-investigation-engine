"""Public pages from the lists that ship with AMLPro: scam patterns in numbers, and a check of "we recover your crypto" offers
(roadmap S13.2.01, S10.15.03).

GET /api/v1/public/scam-patterns: counts only, each with its source, date, licence and limit. No company, person or wallet is named, and no
user data is read. POST /api/v1/public/recovery-check: looks for fixed warning signs in a text and compares its websites and wallets with the
bundled lists. The text is not stored and not logged, and nothing is sent to another service. An empty result is worded as "no finding here",
never as safe: most recovery scams are on no list.
"""
import gzip
import json
import re
from collections import Counter
from functools import lru_cache

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.intel import open_lists
from app.intel.labels import PACK_DIR

router = APIRouter(prefix="/api/v1/public", tags=["Public website"])
MAX_TEXT = 4000
# Words that phishing sites put in their names. Counted, never shown with a site.
NAME_WORDS = ("wallet", "claim", "airdrop", "connect", "app", "swap", "stake", "reward", "support", "bridge", "mint", "restore", "verify", "login", "recover")
PATTERNS_NOTE = ("Counts of what these lists hold. They are not the number of scams, victims or losses, and the lists cannot be added together: they count different things and can overlap. "
                 "A name or wallet that is on no list is not shown to be safe.")
SCAM_PACKS = ("community_mew_darklist", "official_us_forfeiture", "official_fbi_dprk_2023", "official_fbi_bybit_2025", "official_fbi_binance_2026")


def _pack(name: str) -> dict:
    return json.loads((PACK_DIR / f"{name}.json").read_text(encoding="utf-8"))


def _rows(counter) -> list[dict]:
    return [{"name": str(k), "count": n} for k, n in counter]


@lru_cache(maxsize=1)
def patterns() -> dict:
    m, sol, cf, sec = open_lists.meta(), open_lists.solana_meta(), open_lists.complaints_meta(), open_lists.sec_meta()
    words = Counter(w for d in open_lists.domains() for w in NAME_WORDS if w in d.rpartition(".")[0])
    ends = Counter(d.rsplit(".", 1)[-1] for d in open_lists.domains())
    issues, years = Counter(), Counter()
    for company in json.loads(gzip.decompress((open_lists.HERE / "crypto_complaints.json.gz").read_bytes())).values():
        issues.update(company["issues"])
        years.update(company["years"])
    sec_years = Counter(line.split("\t")[1][:4] for line in gzip.decompress((open_lists.HERE / "sec_company_cases.tsv.gz").read_bytes()).decode("utf-8").splitlines())
    sol_years = Counter(last[:4] for _, _, last in open_lists._solana_tokens().values())
    mew, court = _pack("community_mew_darklist"), _pack("official_us_forfeiture")
    thefts = [_pack(p) for p in SCAM_PACKS[2:]]
    by_year = lambda c: _rows(sorted(c.items()))  # noqa: E731
    return {"note": PATTERNS_NOTE, "lists": [
        {"title": "Crypto phishing websites", "count": m["domains"], "unit": "websites", "date": m["date"], "source": m["name"], "url": m["url"], "licence": m["licence"],
         "limit": "A community list at a fixed date. Phishing sites change within days, so new ones are missing.",
         "tables": [{"title": "Words in the names", "note": "A name can hold several of these words.", "rows": _rows(words.most_common(10))}, {"title": "Most frequent endings", "note": "", "rows": _rows(ends.most_common(8))}]},
        {"title": "Complaints about virtual currency in the USA", "count": cf["complaints"], "unit": "complaints", "date": cf["updated"], "source": cf["name"], "url": cf["url"], "licence": cf["licence"],
         "limit": "What consumers reported to one US authority. Complaints are not checked facts, and a year with more complaints can also mean more reporting. The last year is not finished.",
         "tables": [{"title": "What people complained about", "note": "", "rows": _rows(issues.most_common(8))}, {"title": "By year", "note": "", "rows": by_year(years)}]},
        {"title": "US court releases that name a company", "count": sec["releases"], "unit": "releases", "date": sec["updated"], "source": sec["name"], "url": sec["url"], "licence": sec["licence"],
         "limit": "All kinds of securities cases, not only crypto. A release reports a case, which is not always a finding of guilt.", "tables": [{"title": "By year, last ten", "note": "", "rows": by_year(sec_years)[-10:]}]},
        {"title": "Solana tokens whose liquidity was taken out", "count": sol["tokens"], "unit": "tokens", "date": sol["cutoff"], "source": sol["name"], "url": sol["url"], "licence": sol["licence"], "credit": sol["credit"],
         "limit": "A research signal. It occurs in rug pulls and also when a project is given up, so it is not a count of scams.", "tables": [{"title": "By year of the last activity", "note": "", "rows": by_year(sol_years)}]},
        {"title": "Wallets that a community reported as scams", "count": len(mew["entries"]), "unit": "Ethereum addresses", "date": mew["version"], "source": mew["source"], "url": mew["source_url"], "licence": mew["license"],
         "limit": "Community reports, mostly from 2017 and 2018, not official findings.", "tables": [{"title": "By year of the report", "note": "Reports without a date are left out here.", "rows": by_year(Counter(e["publication_date"][:4] for e in mew["entries"] if e.get("publication_date")))}]},
        {"title": "Wallets in US court filings about investment scams", "count": len(court["entries"]), "unit": "addresses", "date": court["version"], "source": "US civil forfeiture complaints", "url": court["entries"][0]["source_url"],
         "licence": "US government work", "limit": "What the government alleged in court, not a finding of guilt. The link opens one of the filings.", "tables": [{"title": "By network", "note": "", "rows": _rows(Counter(e["network"] for e in court["entries"]).most_common())}]},
        {"title": "Wallets that the FBI named in large thefts", "count": sum(len(t["entries"]) for t in thefts), "unit": "addresses", "date": max(t["version"] for t in thefts), "source": "FBI announcements",
         "url": thefts[0]["entries"][0]["source_url"], "licence": "US government work", "limit": "Only addresses that ship with AMLPro, partly a selection. The link opens one of the announcements.",
         "tables": [{"title": "By year of the announcement", "note": "", "rows": by_year(Counter({"2023": len(thefts[0]["entries"]), "2025": len(thefts[1]["entries"]), "2026": len(thefts[2]["entries"])}))}]},
    ]}


SIGNS = (
    ("fee_first", "Payment before any result", "They ask for a fee, tax, deposit or \"gas\" before you get anything back.",
     r"\b(?:up[ -]?front|advance|activation|release|unlock(?:ing)?|processing|recovery|clearance|withdrawal|gas|tax|legal)[ -](?:fees?|payments?|deposits?|charges?)\b|" + r"\bpay (?:us )?(?:first|in advance|up[ -]?front|a (?:small )?(?:fee|deposit))\b"),
    ("wallet_secret", "Request for wallet secrets", "They want your recovery phrase, private key, password or a code, or want you to connect or \"validate\" your wallet.",
     r"\b(?:send|provide|share|enter|submit|give|need|confirm)\b[^.\n]{0,40}\b(?:(?:seed|recovery|secret) (?:phrase|words)|private keys?|passwords?|one[- ]time code|otp)\b|" + r"\b(?:validate|synchroni[sz]e|sync|connect) (?:your |the )?wallet\b"),
    ("guarantee", "Promise of success", "They guarantee that the money comes back. Nobody can promise that.", r"\bguarantee(?:d|s)?\b|\b100 ?% (?:recovery|success|refund|safe)\b|\bmoney[- ]back\b"),
    ("remote_access", "Remote access to your device", "They want you to install a program so that they can control your screen.", r"\b(?:anydesk|teamviewer|quicksupport|remote (?:access|desktop|control)|screen ?shar(?:e|ing))\b"),
    ("hacker", "Hacking for you", "They say that they can hack the thief or \"reverse\" a transaction. A confirmed transaction cannot be reversed.",
     r"\b(?:ethical hackers?|hire a hacker|hack(?:ing)? (?:back|into)|revers(?:e|ing) (?:the |a |your )?(?:blockchain |crypto |bitcoin )?transactions?|crack(?:ing)? the wallet)\b"),
    ("authority", "Claim to be an authority or partner of one", "They say that they work for the police, a court, a bank or an exchange. Call that office on a number from its own website.",
     r"\b(?:fbi|ic3|interpol|europol|cia|police|cyber ?crime (?:unit|department)|federal|government[- ](?:agent|approved|authori[sz]ed)|(?:binance|coinbase|kraken) (?:support|agent|recovery))\b"),
    ("pressure", "Time pressure or secrecy", "They say that you must act today, or must not tell your bank, family or the police.",
     r"\b(?:act now|immediately|within (?:24|48) hours|today only|last chance|before it is too late|do not tell|don't tell|keep (?:this|it) (?:secret|confidential|between us))\b"),
    ("chat_only", "Contact only by chat", "They move you to WhatsApp, Telegram or a private e-mail address.", r"\b(?:whats ?app|telegram|signal)\b|\b[\w.+-]+@(?:gmail|outlook|hotmail|proton(?:mail)?|yahoo)\.\w+\b"),
)
# S10.15.03: the same signs in Hindi, written in Latin letters (Hinglish) or in Devanagari. Devanagari has no reliable \b, so those
# parts are plain phrases.
HINDI = {
    "fee_first": r"\bpehle (?:\w+ )?(?:fees?|fee|charges?|payment|paise|rupaye|deposit)\b|\b(?:fees?|charges?|payment|tax) (?:pehle|advance me|jama karo|jama karna|bhejo|bhejna|dena hoga|deni hogi)\b|"
                 r"पहले\s?(?:फीस|शुल्क|भुगतान|पैसे|जमा)|(?:फीस|शुल्क|टैक्स)\s?(?:जमा|भेजें|भेजो|देना होगा|देनी होगी)",
    "wallet_secret": r"\b(?:seed phrase|recovery phrase|private key|password|otp|pin)\b[^.\n]{0,25}\b(?:bhejo|bhejiye|batao|bataiye|share karo|share kariye|do|dijiye)\b|"
                     r"(?:ओटीपी|पासवर्ड|पिन|सीड फ्रेज़|प्राइवेट की)[^।.\n]{0,25}(?:बताएं|बताओ|भेजें|भेजो|शेयर करें|दें)",
    "guarantee": r"\b(?:pakka|100 ?%|poora|pura) (?:paisa )?(?:wapas|vapas|refund)\b|\bguarantee (?:se|hai)\b|गारंटी|पैसा वापस|पूरा पैसा",
    "remote_access": r"एनीडेस्क|टीमव्यूअर|स्क्रीन शेयर",
    "hacker": r"\bhacker (?:se|ki madad|hire)\b|हैकर|ट्रांजैक्शन (?:वापस|रिवर्स)",
    "authority": r"\b(?:cyber cell|cyber police|cbi|rbi|sebi|ed (?:office|officer)|crime branch)\b|साइबर (?:सेल|पुलिस|क्राइम)|पुलिस|सीबीआई|आरबीआई|सेबी",
    "pressure": r"\b(?:abhi turant|aaj hi|turant|jaldi karo|kisi ko (?:mat|na) batana|kisi ko bhi mat)\b|आज ही|तुरंत|किसी को (?:मत|न) बताएं|किसी को (?:मत|न) बताना",
    "chat_only": r"व्हाट्सएप|व्हाट्सऐप|टेलीग्राम",
}
# The same signs in Spanish (S10.15.03).
SPANISH = {
    "fee_first": r"\b(?:pag(?:ar|ue|ue usted)|deposit(?:ar|e)|enviar?) (?:primero |por adelantado |antes )?(?:una |la )?(?:tarifa|comisi[oó]n|cuota|impuesto|dep[oó]sito)\b|\b(?:tarifa|comisi[oó]n|cuota|impuesto)s? (?:de )?(?:liberaci[oó]n|recuperaci[oó]n|desbloqueo|retiro|tr[aá]mite|gesti[oó]n)\b|\bpor adelantado\b",
    "wallet_secret": r"\b(?:env[ií]e|env[ií]a|enviar(?:nos|me|le)?|comparta|comparte|compartir|ingrese|ingresa|d[eé]me|danos|necesitamos)\b[^.\n]{0,40}\b(?:frase semilla|frase de recuperaci[oó]n|clave privada|contrase[nñ]a|c[oó]digo)\b|\b(?:validar|sincronizar|conectar) (?:su |tu )?billetera\b",
    "guarantee": r"\bgarantiza(?:do|mos)?\b|\b100 ?% (?:garantizado|recuperado|seguro)\b|\bdevoluci[oó]n garantizada\b",
    "remote_access": r"\b(?:acceso remoto|compartir (?:la |su )?pantalla)\b",
    "hacker": r"\b(?:hackers? [eé]ticos?|contratar a un hacker|revertir (?:la |su )?transacci[oó]n)\b",
    "authority": r"\b(?:polic[ií]a|guardia civil|interpol|fiscal[ií]a|polic[ií]a nacional|unidad de (?:delitos|ciberdelitos)|agente federal)\b",
    "pressure": r"\b(?:act[uú]e ahora|inmediatamente|en (?:24|48) horas|solo hoy|[uú]ltima oportunidad|no (?:le )?diga a nadie|no se lo cuente|mant[eé]ngalo en secreto)\b",
}
# The same signs in Portuguese (S10.15.03); denials are read like the Spanish ones ("nunca", "não", "jamais", "sem").
PORTUGUESE = {
    "fee_first": r"\b(?:pagar|pague|depositar|deposite|enviar|envie) (?:primeiro |antecipadamente |antes )?(?:uma |a )?(?:taxa|tarifa|comiss[aã]o|imposto|dep[oó]sito)\b|\b(?:taxa|tarifa|comiss[aã]o|imposto)s? (?:de )?(?:libera[cç][aã]o|recupera[cç][aã]o|desbloqueio|saque|resgate)\b|\bantecipadamente\b",
    "wallet_secret": r"\b(?:envie|enviar(?:-nos|-me)?|compartilhe|compartilhar|informe|digite|passe|precisamos)\b[^.\n]{0,40}\b(?:frase semente|frase de recupera[cç][aã]o|chave privada|senha|c[oó]digo)\b|\b(?:validar|sincronizar|conectar) (?:sua |a )?carteira\b",
    "guarantee": r"\bgarant(?:ido|ida|imos|ia)\b|\b100 ?% (?:garantido|recuperado|seguro)\b|\bdevolu[cç][aã]o garantida\b",
    "remote_access": r"\b(?:acesso remoto|compartilhar (?:a |sua )?tela)\b",
    "hacker": r"\b(?:hackers? [eé]ticos?|contratar um hacker|reverter (?:a |sua )?transa[cç][aã]o)\b",
    "authority": r"\b(?:pol[ií]cia federal|pol[ií]cia civil|pol[ií]cia|interpol|minist[eé]rio p[uú]blico|delegacia de crimes cibern[eé]ticos|agente federal)\b",
    "pressure": r"\b(?:aja agora|imediatamente|em (?:24|48) horas|s[oó] hoje|[uú]ltima chance|n[aã]o conte a ningu[eé]m|mantenha (?:isso )?em segredo)\b",
}
# Russian and French (S10.15.03). Russian is matched without \b at the start, which is reliable for Cyrillic in Python.
RUSSIAN = {
    "fee_first": r"(?:оплатить|оплатите|внести|внесите|перевести|переведите) (?:сначала |заранее |предварительно )?(?:комисси[юя]|сбор|налог|депозит|взнос)|(?:комисси[яю]|сбор|налог) за (?:вывод|возврат|разблокировку|снятие)|предоплат",
    "wallet_secret": r"(?:отправьте|пришлите|сообщите|назовите|введите|продиктуйте)[^.\n]{0,40}(?:сид[- ]?фраз|фраз[уы] восстановления|секретн(?:ую|ой) фраз|приватн(?:ый|ого) ключ|пароль|код из смс|код)",
    "guarantee": r"гарантир(?:уем|овано|ованный)|100 ?% (?:возврат|гарантия)|вернём все деньги|вернем все деньги",
    "remote_access": r"удал[её]нн(?:ый|ого) доступ|демонстраци[юя] экрана",
    "hacker": r"(?:этичн(?:ый|ые) хакер|нанять хакера|отменить (?:транзакцию|перевод))",
    "authority": r"(?:полици[яи]|интерпол|фсб|мвд|прокуратур|киберполици|следователь)",
    "pressure": r"(?:немедленно|срочно|в течение (?:24|48) часов|только сегодня|никому не говорите|никому не рассказывайте|держите в секрете)",
}
FRENCH = {
    "fee_first": r"\b(?:payer|payez|verser|versez|envoyer|envoyez) (?:d'abord |à l'avance |avant )?(?:des |les |une |la )?(?:frais|commission|taxe|dépôt)\b|\bfrais (?:de )?(?:déblocage|récupération|libération|retrait|dossier)\b|\bà l'avance\b",
    "wallet_secret": r"\b(?:envoyez|communiquez|donnez|saisissez|transmettez|partagez)\b[^.\n]{0,40}\b(?:phrase de récupération|phrase secrète|clé privée|mot de passe|code)\b|\b(?:valider|synchroniser|connecter) (?:votre )?portefeuille\b",
    "guarantee": r"\bgaranti(?:e|s|ssons)?\b|\b100 ?% (?:garanti|récupéré|remboursé)\b",
    "remote_access": r"\b(?:accès à distance|partage d'écran|prise en main à distance)\b",
    "hacker": r"\b(?:hackers? éthiques?|engager un hacker|annuler la transaction)\b",
    "authority": r"\b(?:police|gendarmerie|interpol|parquet|brigade (?:de|des) cybercriminalité|agent fédéral)\b",
    "pressure": r"\b(?:agissez maintenant|immédiatement|sous (?:24|48) ?h(?:eures)?|aujourd'hui seulement|dernière chance|n'en parlez à personne|gardez le secret)\b",
}
# German, Turkish and Indonesian (S10.15.03).
GERMAN = {
    "fee_first": r"\b(?:zahlen|zahlen sie|überweisen|überweisen sie) (?:zuerst |vorab |im voraus )?(?:eine |die )?(?:gebühr|steuer|kaution|bearbeitungsgebühr)\b|\b(?:freigabe|bearbeitungs|auszahlungs|rückholungs)gebühr\b|\bvorauszahlung\b",
    "wallet_secret": r"\b(?:senden|schicken|nennen|geben|teilen)\b[^.\n]{0,40}\b(?:seed[- ]?phrase|wiederherstellungsphrase|privaten schlüssel|passwort|code)\b|\bwallet (?:validieren|synchronisieren|verbinden)\b",
    "guarantee": r"\bgarantiert\b|\b100 ?% (?:garantie|zurück|erstattung)\b|\bgeld[- ]zurück[- ]garantie\b",
    "remote_access": r"\b(?:fernzugriff|fernwartung|bildschirm teilen)\b",
    "hacker": r"\b(?:ethische[rn]? hacker|einen hacker beauftragen|transaktion (?:rückgängig machen|zurückholen))\b",
    "authority": r"\b(?:polizei|bka|lka|interpol|staatsanwaltschaft|cybercrime[- ]abteilung)\b",
    "pressure": r"\b(?:sofort|innerhalb von (?:24|48) stunden|nur heute|letzte chance|sagen sie niemandem|erzählen sie niemandem|streng geheim)\b",
}
TURKISH = {
    "fee_first": r"(?:önce|peşin) (?:bir )?(?:ücret|komisyon|vergi|depozito)|(?:serbest bırakma|işlem|çekim|iade) (?:ücreti|komisyonu|vergisi)|ön ödeme",
    "wallet_secret": r"(?:gönderin|gönder|paylaşın|paylaş|söyleyin|söyle|girin)[^.\n]{0,40}(?:kurtarma ifadesi|gizli anahtar|özel anahtar|şifre|parola|kod)|(?:kurtarma ifadesi|özel anahtar|şifre|parola|kod)\w* (?:gönderin|paylaşın|söyleyin|girin)|cüzdan(?:ınızı)? (?:doğrula|senkronize|bağla)",
    "guarantee": r"garanti(?:li|liyoruz)?|% ?100 (?:iade|garanti)",
    "remote_access": r"uzaktan erişim|ekran paylaşımı",
    "hacker": r"etik hacker|hacker tutun|işlemi geri (?:al|çevir)",
    "authority": r"emniyet|polis|siber suçlar|savcılık|interpol",
    "pressure": r"hemen|derhal|(?:24|48) saat içinde|sadece bugün|son şans|kimseye söylemeyin|gizli tutun",
}
INDONESIAN = {
    "fee_first": r"\b(?:bayar|transfer|kirim)(?:kan)? (?:dulu |terlebih dahulu |di muka )?(?:biaya|pajak|deposit|komisi)\b|\bbiaya (?:pencairan|penarikan|pemulihan|administrasi|pembukaan)\b",
    "wallet_secret": r"\b(?:kirim(?:kan)?|berikan|bagikan|masukkan|sebutkan)\b[^.\n]{0,40}\b(?:frasa pemulihan|seed phrase|kunci pribadi|kata sandi|password|kode otp|kode)\b|\b(?:validasi|sinkronkan|hubungkan) dompet\b",
    "guarantee": r"\bdijamin\b|\bgaransi\b|\b100 ?% (?:kembali|dijamin|aman)\b",
    "remote_access": r"\b(?:akses jarak jauh|berbagi layar)\b",
    "hacker": r"\b(?:hacker etis|sewa hacker|membatalkan transaksi)\b",
    "authority": r"\b(?:polisi|polri|bareskrim|interpol|kejaksaan|siber polri)\b",
    "pressure": r"\b(?:segera|sekarang juga|dalam (?:24|48) jam|hanya hari ini|kesempatan terakhir|jangan beritahu siapa pun|rahasiakan)\b",
}
# Chinese, Arabic and Vietnamese (S10.15.03). Chinese and Arabic have no reliable \b here, so those are plain phrases.
CHINESE = {
    "fee_first": r"(?:先|预先|提前)(?:支付|缴纳|交|付)(?:一笔)?(?:手续费|保证金|税费|费用|解冻费)|(?:解冻|提现|退款|追回)(?:手续)?费",
    "wallet_secret": r"(?:发送|提供|告诉|输入|发给)[^。\n]{0,20}(?:助记词|私钥|密码|验证码)",
    "guarantee": r"保证(?:追回|退款|全额)|100%(?:追回|退款)|包追回",
    "remote_access": r"远程(?:控制|协助|桌面)|屏幕共享|向日葵|AnyDesk",
    "hacker": r"黑客|撤销交易|追回链上",
    "authority": r"警察|公安|网警|国际刑警|反诈中心",
    "pressure": r"立即|马上|(?:24|48)小时内|今天之内|不要告诉(?:任何人|家人|银行)|保密",
}
ARABIC = {
    "fee_first": r"(?:ادفع|تدفع|دفع|حوّل|حول)\s+(?:أولا|أولاً|مقدما|مقدماً)?\s*(?:رسوم|عمولة|ضريبة|تأمين)|رسوم\s+(?:الإفراج|السحب|الاسترداد|التحرير)",
    "wallet_secret": r"(?:أرسل|ارسل|أعطني|شارك|أدخل)[^.\n]{0,30}(?:العبارة السرية|عبارة الاسترداد|المفتاح الخاص|كلمة المرور|الرمز)",
    "guarantee": r"(?:مضمون|نضمن|ضمان)\s*(?:استرداد|الاسترداد|100)?",
    "remote_access": r"الوصول عن بعد|مشاركة الشاشة",
    "hacker": r"هاكر|قراصنة أخلاقيين|إلغاء المعاملة",
    "authority": r"الشرطة|الإنتربول|النيابة|الجرائم الإلكترونية",
    "pressure": r"فورا|فوراً|حالا|خلال (?:24|48) ساعة|لا تخبر أحدا|لا تخبر أحداً|سرّي|سري",
}
VIETNAMESE = {
    "fee_first": r"\b(?:trả|nộp|chuyển|đóng) (?:trước )?(?:một khoản )?(?:phí|thuế|tiền cọc|hoa hồng)\b|\bphí (?:giải ngân|rút tiền|khôi phục|mở khóa|xử lý)\b",
    "wallet_secret": r"\b(?:gửi|cung cấp|cho biết|nhập|đọc)\b[^.\n]{0,30}\b(?:cụm từ khôi phục|khóa bí mật|khóa riêng|mật khẩu|mã otp|mã)\b",
    "guarantee": r"\b(?:đảm bảo|cam kết) (?:lấy lại|hoàn tiền|100)\b|\b100 ?% (?:lấy lại|hoàn tiền)\b",
    "remote_access": r"\b(?:truy cập từ xa|chia sẻ màn hình|ultraviewer|teamviewer)\b",
    "hacker": r"\b(?:hacker|hủy giao dịch|đảo ngược giao dịch)\b",
    "authority": r"\b(?:công an|cảnh sát|interpol|viện kiểm sát|bộ công an)\b",
    "pressure": r"\b(?:ngay lập tức|ngay bây giờ|trong (?:24|48) giờ|chỉ hôm nay|không được nói với ai|giữ bí mật)\b",
}
_CHINESE_NOT = re.compile(r"(?:从不|从来不|绝不|不会|不要|请勿|切勿)[^。，,.]{0,8}$")
_ARABIC_NOT = re.compile(r"(?:^|\s)(?:لا|لن|أبدا|أبداً)\s[^.،,]{0,20}$")
_VIETNAMESE_NOT = re.compile(r"\b(?:không bao giờ|không|đừng|chẳng)\b[^.!?;,]{0,25}$", re.I)


_GERMAN_NOT = re.compile(r"\b(?:nie|niemals|kein(?:e|en)?|nicht|ohne)\b[^.!?;,]{0,25}$", re.I)
_TURKISH_NOT = re.compile(r"(?:asla|hiçbir zaman|istemeyiz|istemiyoruz)[^.!?;,]{0,25}$", re.I)
_TURKISH_NOT_AFTER = re.compile(r"^[^.!?;,]{0,25}(?:istemeyiz|istemiyoruz|almayız|almıyoruz|paylaşmayın|söylemeyin)", re.I)
_INDONESIAN_NOT = re.compile(r"\b(?:tidak|tak|jangan|tanpa|tidak pernah)\b[^.!?;,]{0,25}$", re.I)


def _said_german(pattern: str, text: str) -> bool:
    """German often puts "nie" or "nicht" right after the verb ("Teilen Sie nie Ihr Passwort"), inside the matched phrase."""
    inside = re.compile(r"\b(?:nie|niemals|nicht|kein(?:e|en)?)\b", re.I)
    return any(not (_GERMAN_NOT.search(text[max(0, m.start() - 40):m.start()]) or inside.search(m.group(0)))
               for m in re.finditer(pattern, text, re.I))


def _said_turkish(pattern: str, text: str) -> bool:
    """Turkish puts the negation in the verb after the phrase ("önce ücret istemeyiz")."""
    return any(not (_TURKISH_NOT.search(text[max(0, m.start() - 40):m.start()]) or _TURKISH_NOT_AFTER.search(text[m.end():m.end() + 30]))
               for m in re.finditer(pattern, text, re.I))


_RUSSIAN_NOT = re.compile(r"(?:никогда|не|без)\s+(?:\S+\s+){0,3}$", re.I)
_FRENCH_NOT = re.compile(r"\b(?:jamais|ne|n'|sans|pas)\b[^.!?;,]{0,25}$|\bn'\w*[^.!?;,]{0,25}$", re.I)


def _said_with(negation, pattern: str, text: str) -> bool:
    return any(not negation.search(text[max(0, m.start() - 40):m.start()]) for m in re.finditer(pattern, text, re.I))


_SPANISH_NOT = re.compile(r"\b(?:nunca|no|jam[aá]s|jamais|sin|sem)\b[^.!?;,]{0,25}$|(?<!\w)n[aã]o\b[^.!?;,]{0,25}$", re.I)


def _said_spanish(pattern: str, text: str) -> bool:
    """A Spanish sign not denied just before it ("nunca pedimos una comisión por adelantado")."""
    return any(not _SPANISH_NOT.search(text[max(0, m.start() - 40):m.start()]) for m in re.finditer(pattern, text, re.I))


_HINDI_NOT = re.compile(r"\b(?:nahi|nahin|mat|kabhi nahi)\b|नहीं|कभी नहीं", re.I)


def _said_hindi(pattern: str, text: str) -> bool:
    """A Hindi sign that is not denied around it ("hum pehle fee nahi lete", "हम कभी ओटीपी नहीं मांगते")."""
    for m in re.finditer(pattern, text, re.I):
        before, after = text[max(0, m.start() - 25):m.start()], text[m.end():m.end() + 20]
        if not (_HINDI_NOT.search(after.split(".")[0].split("।")[0]) or re.search(r"कभी\s*$|\bkabhi\s*(?:bhi\s*)?$", before, re.I)):
            return True
    return False


DO = ("Do not pay and do not share secrets. Stop the contact; you owe no explanation.", "Keep the messages, addresses, names and payment details. Do not delete the chat.",
      "Report it to the police or the cybercrime portal of your country, and tell your bank or exchange at once if you paid.", "If you shared a recovery phrase, move what is left to a new wallet that you create yourself.",
      "Be careful with later contacts: people who paid once are often approached again, also by the same group.")
CHECK_NOTE = "This check knows only fixed warning signs and lists at a fixed date. Most recovery scams are on no list. No finding does not mean that an offer is honest."
_HOST = re.compile(r"(?<![@\w.-])(?:https?://)?((?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24})(?![\w-])", re.I)
_WALLET = re.compile(r"\b(?:0x[0-9a-fA-F]{40}|bc1[0-9a-z]{25,87}|[13][1-9A-HJ-NP-Za-km-z]{25,34}|T[1-9A-HJ-NP-Za-km-z]{33})\b")


@lru_cache(maxsize=1)
def _wallets() -> dict[str, tuple[str, str]]:
    out = {}
    for name in SCAM_PACKS:
        pack = _pack(name)
        for e in pack["entries"]:
            key = e["address"].lower() if e["address"].lower().startswith(("0x", "bc1")) else e["address"]
            out[key] = (e["label"], e.get("source") or pack["source"])
    return out


class OfferIn(BaseModel):
    model_config = {"extra": "forbid"}
    text: str = Field(min_length=3, max_length=MAX_TEXT)


def _said(pattern: str, text: str) -> bool:
    """The sign is in the text and not denied just before it, as in "we never ask for a fee"."""
    return any(not re.search(r"\b(?:never|not|no|without|cannot|\w+n't)\b[^.!?;,]{0,25}$", text[max(0, m.start() - 40):m.start()], re.I) for m in re.finditer(pattern, text, re.I))


def check_offer(text: str) -> dict:
    plain = re.sub(r"\s+", " ", text.replace("’", "'"))
    found = [{"id": i, "title": title, "why": why} for i, title, why, pattern in SIGNS
             if _said(pattern, plain) or (i in HINDI and _said_hindi(HINDI[i], plain)) or (i in SPANISH and _said_spanish(SPANISH[i], plain))
             or (i in PORTUGUESE and _said_spanish(PORTUGUESE[i], plain))
             or (i in RUSSIAN and _said_with(_RUSSIAN_NOT, RUSSIAN[i], plain))
             or (i in FRENCH and _said_with(_FRENCH_NOT, FRENCH[i], plain))
             or (i in GERMAN and _said_german(GERMAN[i], plain))
             or (i in TURKISH and _said_turkish(TURKISH[i], plain))
             or (i in INDONESIAN and _said_with(_INDONESIAN_NOT, INDONESIAN[i], plain))
             or (i in CHINESE and _said_with(_CHINESE_NOT, CHINESE[i], plain))
             or (i in ARABIC and _said_with(_ARABIC_NOT, ARABIC[i], plain))
             or (i in VIETNAMESE and _said_with(_VIETNAMESE_NOT, VIETNAMESE[i], plain))]
    hosts = list(dict.fromkeys(h.lower() for h in _HOST.findall(plain)))[:20]
    wallets = list(dict.fromkeys(_WALLET.findall(plain)))[:20]
    sites = [{"website": h, "listed": open_lists.check(h)["listed"]} for h in hosts]
    known = [(w, _wallets().get(w.lower() if w.lower().startswith(("0x", "bc1")) else w)) for w in wallets]
    addresses = [{"address": w, "listed": k is not None, "label": k[0] if k else None, "source": k[1] if k else None} for w, k in known]
    hits = sum(x["listed"] for x in sites + addresses)
    m = open_lists.meta()
    return {"signs": found, "websites": sites, "wallets": addresses,
            "summary": (f"{len(found)} warning sign{'' if len(found) == 1 else 's'} and {hits} entr{'y' if hits == 1 else 'ies'} on the lists. Do not pay and do not share secrets." if found or hits
                        else "Nothing was found here, and that does not mean that the offer is honest. Do not pay a fee before you have the money back."),
            "list_date": m["date"], "source": {"name": m["name"], "url": m["url"], "licence": m["licence"]}, "note": CHECK_NOTE, "stored": False}


@router.get("/scam-patterns")
def scam_patterns():
    return patterns()


@router.get("/recovery-scams")
def recovery_signs():
    return {"signs": [{"id": i, "title": t, "why": w} for i, t, w, _ in SIGNS], "do": DO, "note": CHECK_NOTE}


@router.post("/recovery-check")
def recovery_check(payload: OfferIn):
    return check_offer(payload.text)
