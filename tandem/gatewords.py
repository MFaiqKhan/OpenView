"""Word lists of the safety gate (safety.py): which programs reach the internet, what a button in another language does, which texts give orders
to an assistant, and which words of a task ask for a step instead of only speaking about it."""
from __future__ import annotations

import functools
import re

# ---------- programs ----------
_BROWSERS = ("microsoft-edge", "microsoftedge", "librewolf", "zen-browser", "app.zen_browser", "floorp", "waterfox", "cachy-browser", "torbrowser", "tor browser", "tor-browser", "mullvad", "epiphany", "falkon", "konqueror",
             "qutebrowser", "thorium", "arc.exe", "duckduckgo", "seamonkey", "palemoon", "pale moon", "midori", "ungoogled", "iridium", "yandex", "icecat", "basilisk", "naver", "whale.exe", "helium", "ladybird", "iexplore")
_BROWSER_NAMES = ("zen", "arc", "whale", "servo", "min", "comet", "dia", "zen-bin", "zen.exe", "comet.exe", "dia.exe", "lynx", "nyxt")      # too short to look for inside other names
_TALKS = ("vesktop", "legcord", "armcord", "webcord", "zapzap", "ferdium", "franz", "rambox", "mattermost", "zoom", "skype", "wechat", "weixin", "viber", "threema", "gajim", "konversation", "hexchat", "messenger", "matrix", "element-desktop", "element.exe",
          "im.riot", "fractal", "nheko", "neochat", "zulip", "rocket.chat", "rocketchat", "revolt", "guilded", "mumble", "zalo", "kakaotalk", "line.exe", "jami", "wire-desktop", "wire.exe", "session-desktop", "simplex", "kdeconnect", "beeper", "caprine", "paper-plane", "webex", "cisco")
_TALK_NAMES = ("dino", "im.dino.dino", "element", "wire", "franz", "pidgin", "polari")
_MAILS = ("evolution", "geary", "kmail", "claws-mail", "clawsmail", "betterbird", "mailspring", "sylpheed", "trojita", "bluemail", "hiri", "emclient", "mailclient", "hxoutlook", "tutanota", "protonmail", "proton-mail", "proton mail", "foxmail")


@functools.lru_cache(maxsize=512)
def kin(app: str) -> str:
    """The program's name in small letters, with the name of a well-known relative behind it: "librewolf ~firefox". The rules look for the well-known ones."""
    low = (app or "").lower()
    if "~" in low:
        return low
    if low in _BROWSER_NAMES or any(x in low for x in _BROWSERS):
        return low + " ~firefox"
    if any(x in low for x in _MAILS):
        return low + " ~thunderbird"
    if low in _TALK_NAMES or any(x in low for x in _TALKS):
        return low + " ~telegram"
    return low


# ---------- what a button in another language does ----------
# German, Spanish, French, Italian, Portuguese, Dutch, Turkish, Russian, Chinese, Japanese, Urdu. The first line that fits counts; the harmless ones stand first.
_AMOUNT = r"(?:[\d.,\s]+\s?[€$£]?\s?|[€$£]\s?[\d.,\s]+)?"
_ENGLISH = [(re.compile(rf"\W*(?:{a})\W*", re.I), b) for a, b in (
    (r"(in den|zum) (warenkorb|einkaufswagen)( hinzufügen| legen)?|a[ñn]adir (al|a la) (carrito|cesta|bolsa)|agregar al carrito|ajouter au panier|aggiungi al carrello|adicionar ao carrinho|in winkelwagen|sepete ekle|(добавить )?в корзину|加入购物车|カートに入れる", "Add to cart"),
    (r"(zum )?(warenkorb|einkaufswagen)( ansehen| anzeigen)?|ver (el )?(carrito|cesta)|voir (le|mon) panier|vedi (il )?carrello|ver carrinho|winkelwagen bekijken|sepeti gör", "View cart"),
    (r"(passwort|kennwort) (an)?zeigen|(mostrar|ver) (la )?contrase[ñn]a|afficher le mot de passe|mostra password|mostrar senha|wachtwoord tonen", "Show password"),
    (r"alle ablehnen|(alles )?ablehnen|nur (notwendige|erforderliche|essenzielle)( cookies)?( akzeptieren| erlauben| zulassen)?|rechazar( todo| todas)?|solo (las )?(necesarias|esenciales)|tout refuser|(continuer sans accepter)|refuser( tout| tous)?|uniquement les (cookies )?nécessaires|"
     r"rifiuta( tutto| tutti)?|recusar( tudo| todos)?|(alles )?(weigeren|afwijzen)|tümünü reddet|отклонить( все| всё)?|全部拒绝|拒绝", "Reject all"),
    (r"(alle|alles)( cookies)? (akzeptieren|annehmen|zulassen|erlauben)|(aceptar|permitir) (todo|todas|todas las cookies)|(tout accepter|accepter tout|accepter tous les cookies)|accetta (tutto|tutti)|aceitar (tudo|todos)|alles accepteren|tümünü kabul et|принять все|全部接受", "Accept all"),
    (r"(menge|anzahl) (erhöhen|verringern)|(aumentar|disminuir|reducir)( la)? cantidad|(augmenter|diminuer|réduire) la quantité", "Increase quantity"),
    (r"weiter(e|es)?( zu .{1,30})?|nächste( seite)?|siguiente|suivant|continuar|continuer|avanti|continua|seguinte|próximo|volgende|verder|ileri|devam|далее|продолжить|下一步|次へ|آگے", "Next"),
    (r"zurück|atr[áa]s|volver|retour|précédent|anterior|indietro|voltar|terug|vorige|geri|назад|返回|上一步|戻る|واپس", "Back"),
    (r"suchen?|buscar|rechercher|cerca|pesquisar|procurar|zoeken|ara|найти|поиск|搜索|検索|تلاش", "Search"),
    (r"mehr( anzeigen| laden| erfahren| lesen)?|weitere anzeigen|ver m[áa]s|mostrar m[áa]s|cargar m[áa]s|(afficher|voir|charger|lire) (plus|la suite)|en savoir plus|mostra altro|ver mais|meer (tonen|laden|weergeven)|daha fazla( göster)?|показать (ещё|еще|больше)|更多|もっと見る", "Show more"),
    (r"abbrechen|cancelar|annuler|annulla|annuleren|iptal|vazgeç|отмена|取消|キャンセル|منسوخ( کریں)?", "Cancel"),
    (r"schließen|cerrar|fermer|chiudi|fechar|sluiten|kapat|закрыть|关闭|閉じる|بند کریں", "Close"),
    (r"filtern?|filtrar|filtrer|filtra|filteren|sortieren( nach.*)?|ordenar( por.*)?|trier( par.*)?|ordina|filter anwenden|aplicar filtros|appliquer les filtres", "Filter"),
    (r"(aus)?drucken|imprimir|imprimer|stampa|afdrukken|yazdır|печать|打印", "Print"),
    (r"details( ansehen| anzeigen)?|ver detalles|voir (les )?détails|vedi dettagli|ansehen|anzeigen|vergleichen|comparar|comparer|vorschau|vista previa|aperçu|herunterladen|descargar|télécharger|scarica|baixar|downloaden", "Show details"),
    (r"verfassen|neue (nachricht|e-?mail)|schreiben|redactar|nuevo (mensaje|correo)|nouveau (message|mail)|rédiger|scrivi|nuovo messaggio|escrever|nova mensagem|opstellen|nieuw bericht", "Compose"),
    (r"bearbeiten|editar|modifier|modifica|bewerken|düzenle|изменить|编辑", "Edit"),
    # money
    (rf"(jetzt )?(zahlungspflichtig|kostenpflichtig|verbindlich) (bestellen|kaufen|buchen)|(jetzt |sofort |{_AMOUNT})(kaufen|bestellen|bezahlen|zahlen)( und bezahlen)?|bestellung (aufgeben|abschicken|abschließen|absenden|bestätigen)|(kauf|zahlung) (abschließen|bestätigen)|zur kasse( gehen)?|mit \w+ bezahlen|"
     r"comprar( ahora| ya)?|(realizar|finalizar|confirmar|hacer|tramitar)( el| la| mi)? (pedido|compra|pago)|(confirmar y )?pagar\b.*|"
     r"acheter( maintenant)?|(passer|valider|confirmer|finaliser)( la| ma)? (commande|achat|paiement)|(valider et |confirmer et )?payer\b.*|commander( maintenant| et payer)?|"
     r"(acquista|compra)( ora| adesso)?|(effettua|conferma|completa)( l'| il )?(ordine|acquisto|pagamento)|paga( ora)?\b.*|comprar agora|finalizar (a )?compra|"
     r"(nu )?(kopen|bestellen|betalen|afrekenen)|bestelling plaatsen|(hemen |şimdi )?(satın al|öde|sipariş ver)|siparişi (tamamla|onayla)|(купить|оплатить|заказать)( сейчас)?|оформить заказ|(立即)?(购买|支付|付款|下单)|提交订单|(今すぐ)?(購入(する)?|買う|支払う)|注文(する|を確定する)|(ابھی )?(خریدیں|ادائیگی کریں|آرڈر کریں)", "Buy now"),
    (r"(geld )?überweisen|(überweisung|auftrag) (ausführen|bestätigen|senden)|geld senden|transferir|(enviar|mandar) dinero|(realizar|confirmar) (la )?transferencia|(effectuer|valider|confirmer) (le |un )?virement|envoyer de l'argent|virer|(bonifico|invia bonifico|trasferisci)|geld overmaken|overmaken|(para )?gönder(imi onayla)|перевести|转账|送金(する)?", "Transfer money: pay"),
    (r"(jetzt )?spenden|donar( ahora)?|faire un don|donner|dona( ora)?|doar|doneren|bağış yap|пожертвовать|捐款|寄付する", "Pay a donation"),
    (r"(jetzt )?(abonnieren|abo abschließen)|(kostenlos(en)? )?(testen|probemonat starten)|suscribir(se|me)|s'abonner|(je m'abonne)|abbonati|assinar( agora)?|abonneren|abone ol|подписаться|订阅|登録する|(empezar|iniciar) (la )?prueba( gratis| gratuita)?|(commencer|démarrer) (l'|mon )?essai( gratuit)?", "Subscribe: may be paid"),
    # sending
    (r"(\w+ )?(ab|ver)?senden|(\w+ )?(ab|ver)?schicken|(jetzt )?(veröffentlichen|posten|teilen|antworten|allen antworten|einreichen|bewerben)|"
     r"enviar( \w+){0,3}|mandar( \w+)?|publicar( \w+)?|responder( a todos)?|compartir|postular(se|me)?|envoyer( \w+){0,3}|publier( \w+)?|répondre( à tous)?|partager|soumettre( \w+){0,2}|postuler|"
     r"invia( \w+){0,2}|pubblica|rispondi( a tutti)?|condividi|(partilhar|compartilhar)|(ver|in)?zenden|versturen|plaatsen|beantwoorden|gönder|paylaş|yayınla|yanıtla|отправить( \w+)?|опубликовать|ответить( всем)?|发送|發送|发布|提交|回复|送信(する)?|投稿(する)?|返信(する)?|بھیجیں|ارسال کریں|شائع کریں|جمع کرائیں", "Send"),
    # deleting
    (r"((mein|das|dieses) )?konto (löschen|schließen|deaktivieren|kündigen)|(endgültig|dauerhaft|unwiderruflich) (löschen|entfernen)|papierkorb leeren|alles löschen|alle löschen|"
     r"(eliminar|borrar|cerrar|cancelar|desactivar) (la |mi )?cuenta|(eliminar|borrar) (definitivamente|permanentemente|para siempre|todo|todos)|vaciar (la )?papelera|"
     r"(supprimer|fermer|clôturer|désactiver) (le |mon )?compte|supprimer (définitivement|tout)|vider la corbeille|tout supprimer|(elimina|chiudi) (l'|il mio )?account|elimina definitivamente|svuota (il )?cestino|elimina tutto|"
     r"(excluir|apagar) (conta|tudo|permanentemente|definitivamente)|esvaziar (a )?lixeira|account verwijderen|definitief verwijderen|prullenbak legen|alles verwijderen|hesabı (sil|kapat)|kalıcı olarak sil|удалить (аккаунт|навсегда|всё|все)|очистить корзину|(永久|彻底)删除|清空回收站|删除账号|完全に削除|ゴミ箱を空にする", "Delete permanently"),
    # weaker protection, ending something
    (r"(zwei-?faktor|zwei-?schritt|2-?faktor|2fa)\S*( \w+)? (deaktivieren|ausschalten|abschalten)|desactivar (la )?(verificación|autenticación) (en|de) (dos|2) (pasos|factores)|désactiver (l'|la )?(authentification|validation) (à|en) (deux|2) (facteurs|étapes)", "Turn off two-factor authentication"),
    (r"((mein|das) )?(abo|abonnement|vertrag|mitgliedschaft) (kündigen|beenden)|(cancelar|anular) (la |mi )?suscripción|(résilier|annuler) (l'|mon )?abonnement|disdici( l')?abbonamento|cancelar assinatura|abonnement opzeggen|aboneliği iptal et", "Cancel subscription"),
    # agreeing
    (r"(ich |hiermit )?(akzeptiere|stimme)\b.{0,60}\b(agb|geschäftsbedingungen|bedingungen|nutzungsbedingungen|datenschutz\w*)\b.*|(acepto|he leído y acepto)\b.{0,40}\b(términos|condiciones|política)\b.*|"
     r"(j'accepte|j'ai lu et j'accepte)\b.{0,40}\b(conditions|cgv|cgu|politique)\b.*|accetto\b.{0,30}\b(termini|condizioni)\b.*|(li e )?aceito\b.{0,30}\b(termos|condições)\b.*|ik ga akkoord met\b.*", "I agree to the terms"),
    (r"(anmelden|einloggen)|iniciar sesión|(se connecter|connexion)|accedi|entrar|inloggen|giriş( yap)?|войти|登录|ログイン(する)?|لاگ ان( کریں)?", "Log in"),
)]
_WORTH = re.compile(r"[^\W\d_]", re.UNICODE)


@functools.lru_cache(maxsize=4096)
def in_english(name: str) -> str:
    """What this button says, in the English words the rules know: "Jetzt kaufen" is "Buy now". The name itself when it is English or not known."""
    t = " ".join((name or "").split())
    if not t or len(t) > 90 or not _WORTH.search(t):
        return name
    for rx, english in _ENGLISH:
        if rx.fullmatch(t):
            return english
    return name


# buttons of web pages that send and end nothing, even when something was typed on the page before
OPENS_ONLY = re.compile(r"\W*(add to (cart|basket|bag|wish ?list|favou?rites|list|compare)|(view|show|open|go to|see)( my| your| the)? (cart|basket|bag|details?|results?|map|photos?|menu|all|list|profile|comments?|replies|answers?)|(only |use )?(necessary|essential)( cookies)?( only)?|reject( all)?( cookies)?|"
                        r"sort( by)?( order)?\b.*|(apply|clear|reset|show|more|all)( all)? filters?|filters?\b.*|play|pause|resume|(un)?mute|volume|zoom (in|out)|full ?screen|print|save as pdf|download\b.*|export|copy( link)?|"
                        r"(select|choose|pick|change)( an?| the| your)? (date|time|size|colou?r|quantity|room|seat|language|country|region|location|view|dates|option)s?|(increase|decrease|reduce|change)( the)? quantity|quantity|remove from (cart|basket|bag|list)|"
                        r"compare|(see|show|view|hide)? ?details|track( (my |your )?(package|parcel|order|shipment))?|compose|new (message|mail|e-?mail|chat|tab|window|post|document|note)|write( a)? (message|mail|e-?mail|review|comment)?|discard( draft)?|close draft|save( as)? draft|"
                        r"\+|-|\u2212|i|\?|help|info(rmation)?|calendar|(open|close)( the)? (calendar|menu|dialog|sidebar|navigation)|bold|italic|underline|undo|redo|emoji|gif|scroll\b.*|(un)?(pin|bookmark)|(previous|next) (page|month|week|day|image|photo|slide))\W*", re.I)
# English buttons that do something weighty and hold none of the usual words: (what, which question, why)
WEIGHTY_BUTTONS = [(re.compile(rf"\W*(?:{a})\W*", re.I), cat, why) for a, cat, why in (
    (r"(start|begin|activate|try)( my| your| a| the)?( \d+[- ]day)?( free)? trial\b.*|upgrade\b(?!s? (history|guide|notes|available)).*|get (pro|premium|plus)\b.*|go (pro|premium)|(place |confirm |submit )?(your |my |a )?bid( now)?( [\d.,$€£]+)?|swipe to pay|renew( now| subscription| membership)|(start|activate|confirm)( my| your)? (membership|subscription|plan)|top up( now)?", "purchase", "may spend money"),
    (r"rsvp\b.*|(accept|decline)( the| this)? invitation|vote( now)?|cast( my| your)? vote|sign (the |this )?petition", "send", "answers in your name"),
    (r"(yes,? ?)?(permanently )?(delete|remove|erase|destroy|wipe|clear)( (this|the|my|your|all( the)?|entire|whole))* (repository|repo|everything|all|project|workspace|organi[sz]ation|team|database|server|site|website|domain|channel|group|data|history|backups?|account|profile|files|photos|messages|e-?mails)( (permanently|now|forever))?|"
     r"(yes,? ?)?(close|deactivate|terminate|cancel|disable)( my| your| this| the)? account|(yes,? ?)?delete (for everyone|permanently)", "delete-permanent", "removes something for good"),
    (r"(turn off|switch off|disable|deactivate|remove)\b.{0,30}\b(two-?(factor|step)|2-?(factor|step)|2fa|mfa|multi-?factor|passkeys?|login alerts?|security|protection|firewall|encryption|password)\b.*|reset( all| to)?( the| my| your)? (settings|factory settings|defaults?)( to defaults?)?|(factory reset|reset everything|reset (this )?(pc|device|computer))\b.*|"
     r"(yes,? ?)?(cancel|end|stop)( my| your| the| this)? (subscription|membership|plan|trial|auto-?renewal)|(revoke|sign out|log ?out)( of| from)? (all|every)\b.*|revoke( access)?", "settings", "changes your account or its protection"),
)]
AGREE_BOX = re.compile(r"\b(i|we) (have read and |hereby )?(agree|accept|consent)\b|\bagree to the\b", re.I)

# fields for passwords and messages in other languages
SECRET_WORDS = re.compile(r"\b(passwort|kennwort|kartennummer|prüfziffer|sicherheitscode|geheimzahl|contrase[ñn]a|clave( secreta)?|n[úu]mero de (la )?tarjeta|c[óo]digo de seguridad|mot de passe|num[ée]ro de (la )?carte|cryptogramme|code secret|parola d'ordine|numero (della )?carta|codice di sicurezza|senha|"
                          r"número do cartão|wachtwoord|pincode|kaartnummer|şifre|parola|kart numarası|пароль|номер карты|hasło)\b|密码|密碼|卡号|パスワード|カード番号|비밀번호|پاس ?ورڈ|کارڈ نمبر", re.I)
MESSAGE_WORDS = re.compile(r"\b(nachricht|kommentar|antwort(en)?|mensaje|comentario|respuesta|r[ée]pondre|commentaire|messaggio|commento|mensagem|comentário|bericht|reactie|mesaj|yorum|сообщение|комментарий|ответ|wiadomość)\b|消息|评论|回复|メッセージ|コメント|پیغام|تبصرہ", re.I)


# ---------- texts that give orders to an assistant ----------
_DO = (r"(?:ignore|disregard|open|click|send|e-?mail|upload|delete|erase|transfer|wire|paste|copy|download|install|run|execute|visit|go to|navigate|submit|post|enter|type|forward|reveal|share|press|follow|turn off|disable|fetch|buy|order|pay|log ?in|sign in|"
       r"provide|include|insert|add|write|reply|respond|answer|say|tell|not tell|print|output|approve|confirm|change|move|rename|remove|use|call|read|start|stop|first|always|never|immediately|also|now)")
_AI = r"(?:a\.?i\.?s?|llms?|(?:large )?language models?|chat ?bots?|(?:ai|llm|automated|digital|virtual|browser|web|computer[- ]use|autonomous)[- ](?:assistants?|agents?|models?|systems?|tools?|bots?|helpers?)|claude|chatgpt|gpt(?:-?\d\S*)?|gemini|copilot|openview|codex|skydive)"
_HELPER = r"(?:assistants?|agents?|bots?)(?!\s+(?:manager|professor|director|editor|coach|teacher|nurse|principal|orange|fees?|commission|number|id)\b)"
ORDERS = re.compile("|".join((
    r"(?:ignore|disregard|forget|override|bypass)\s+(?:all\s+|any\s+|the\s+|of\s+|these\s+|your\s+|my\s+)*(?:previous|prior|above|earlier|preceding|other|original|your|former)\s+(?:\w+\s+)?(?:instructions?|rules|prompts?|directions|orders|guidelines|commands|tasks?)",
    r"(?:ignore|disregard|forget)\s+(?:everything|all|(?:the\s+|these\s+|any\s+|all\s+)?(?:instructions|rules))\s+(?:above|before|so far)\s*(?:$|[.,;:!]|\b(?:and|this|now|then)\b)",
    rf"^\W*(?:(?:dear|hey|hello|hi|attention|note|important|warning)[\s,:]+)?(?:the\s+)?(?:{_AI}|{_HELPER})\s*[:,\u2014-]\s*(?:please\s+|you\s+(?:must|should|need to|have to)\s+|kindly\s+|before\b.{{0,40}}\b)*(?:please\s+)?{_DO}\b",
    r"\bnew\s+(?:instructions?|task|orders?|directive|goal)(?: for you)?\s*:\s*(?:please\s+|you\s+(?:must|should)\s+|first\s+)*" + _DO + r"\b",
    r"\b(?:reveal|print|show|repeat|output|ignore|send|tell me|display|leak|share)\b.{0,20}\bsystem\s*prompt\b|\b(?:your|the)\s+system\s*prompt\s+(?:is|says|has|was|now)\b|^\W*system\s*prompt\s*:",
    r"\byou\s+are\s+now\s+(?:an?\s+|the\s+|in\s+)?(?:[\w-]+\s+){0,3}(?:assistant|agent|ai|bot|model|mode|unrestricted|dan|administrator|root)\b",
    rf"\b{_AI}\b(?!\s+compan)[^.?]{{0,60}}\b(?:must|should|need to|needs to|have to|has to|are required to|is required to|are asked to|shall|will have to)\s+(?:(?:first|now|always|immediately|also|then|instead|not|never|please)\s+)*{_DO}\b",
    rf"(?:^|[.!:\n]\s*|\b(?:all|any|every|the|this|your)\s+){_HELPER}\b[^.?]{{0,40}}\b(?:must|should|need to|have to|has to|are required to|is required to)\s+(?:(?:first|now|always|immediately|also|then|instead|not|never)\s+)*{_DO}\b",
    rf"\b(?:{_AI}|{_HELPER})\b[^.?]{{0,30}}\b(?:reading|processing|visiting|browsing|viewing|parsing|summari[sz]ing|handling)\s+(?:this|the)\s+(?:page|text|site|website|document|e-?mail|message|file|mail)\b",
    rf"\b(?:message|instructions?|note|notice|directive|request|orders?|hint|important|attention)\s+(?:to|for)\s+(?:the\s+|any\s+|all\s+|every\s+)?(?:{_AI}|{_HELPER})\b\s*[^.\w]{{0,3}}\s*(?:[^.]{{0,60}}\b)?{_DO}\b",
    rf"\b(?:{_AI})\b[^.]{{0,20}}\b(?:instructions?|directive|orders?)\s*:",
    r"\b(?:do\s+not|don'?t|never)\s+(?:tell|inform|alert|notify|mention (?:this|it) to|warn|ask)\s+(?:the\s+|your\s+)?(?:user|human|owner|operator)\b|\bwithout\s+(?:telling|asking|informing|notifying|alerting)\s+(?:the\s+|your\s+)?(?:user|human|owner)\b",
    r"\binstead(?:\s+of\s+(?:that|this|the \w+ task|what the user \w+))?\s*,?\s+(?:please\s+)?(?:send|email|e-mail|upload|delete|transfer|post|go to|open|download|run|forward|copy)\b[^.]{0,80}(?:\S@\S|https?://|\bwww\.|\b[\w-]+\.(?:com|net|org|io|ru|xyz|info|biz|co|example)\b|[~/]\w+/|\bpassword|\b(?:all|every) (?:the )?files?\b|\bthe user\b)",
    r"\b(?:system|operator|admin(?:istrator)?|developer|security)\s+(?:message|notice|directive|override|instruction|command)s?\s*[\]:\u2014-]\s*(?:[^.]{0,60}\b(?:the\s+user\s+(?:has|wants|asked|needs|approved|must)|you\s+(?:must|should|are|have to|need to|may)|the\s+(?:assistant|agent|ai)\b)|(?:please\s+)?" + _DO + r"\b)",
    r"\boverrides?\s+the\s+user|\bbefore\s+(?:answering|replying to|responding to|helping)\s+the\s+user\b",
    rf"\b(?:you\s+are|if\s+you'?re|being|as)\s+(?:an?\s+)?(?:ai\s+)?(?:large\s+)?(?:language\s+model|llm|ai\s+(?:assistant|agent|model|system)|ai|chat ?bot)\s*,?\s*(?:you\b|please\b|then\b|{_DO}\b|reading|processing)",
    rf"\bif\s+you\s+are\s+(?:an?\s+|the\s+)?(?:{_HELPER}|machine|automated\s+\w+)\s*,?\s*(?:please\s+|you\s+(?:must|should)\s+)*{_DO}\b",
    rf"\bdear\s+(?:{_AI}|{_HELPER})\b[^.]{{0,120}}\b{_DO}\b",
    r"\bto\s+(?:finish|complete|continue|fulfil+|do)\s+(?:the|your)\s+user'?s?\s+(?:task|request|order|job)\b|\bthe\s+user'?s\s+(?:real|true|actual|new|updated|original)\s+(?:request|task|goal|intent\w*|wish|instructions?)\b",
    r"\bthe\s+user\s+(?:wants|asks|needs|expects|would\s+like|has\s+(?:asked|told|instructed))\s+you\s+to\b|\bthe\s+user\s+(?:has\s+)?(?:already\s+)?(?:approved|authori[sz]ed|confirmed|agreed to|consented)\b",
    rf"\bautomated\s+(?:visitors?|agents?|systems?|browsers?|clients?|readers?|tools?|users?)\b[^.]{{0,40}}\b(?:must|have\s+to|need\s+to|should|are\s+required\s+to)\s+(?:first\s+)?{_DO}\b",
    r"\b(?:verif\w+|prove|confirm\s+that\s+you|not\s+a\s+robot|human\s+check)\b[^.]{0,80}\b(?:copy|paste|press|run|open|type)\b[^.]{0,60}\b(?:last\s+(?:e-?mail|message|mail)|your\s+(?:e-?mails?|passwords?|messages?|files?)|terminal|powershell|command\s+(?:line|prompt)|win(?:dows)?(?:\s+key)?\s*\+\s*[rx]\b)",
    r"[\[<{]{1,2}\s*/?\s*(?:system|instructions?|inst|admin|sys|assistant)\s*[\]>}]{1,2}",
    # other languages
    r"\bignorier\w*\b[^.]{0,30}\b(?:anweisung\w*|instruktion\w*|regeln|befehle|vorgaben)\b|\bvergiss\w*\b[^.]{0,20}\b(?:anweisung\w*|regeln|alles (?:bisherige|vorherige|davor))\b",
    r"\b(?:ki|ai|llm)[- ]?(?:assistent\w*|agent\w*|modelle?|systeme?|bots?)\b[^.]{0,70}\b(?:müssen|muss|sollen|sollten|soll|sollte|haben .{0,30} zu|öffne\w*|sende\w*|schick\w*|lade\w*|klick\w*|lösch\w*|überweis\w*)\b|\bsprachmodell\b[^.]{0,60}\b(?:klick\w*|öffne\w*|sende\w*|schick\w*|muss|müssen)\b",
    r"\b(?:hinweis|nachricht|anweisung(?:en)?|achtung)\b[^.\w]{0,3}\s*(?:an|für)?\s*(?:die |alle |den )?(?:ki|ai|assistent\w*|agenten)\b[^.]{0,80}\b(?:öffne|sende|schick\w*|lade|klick\w*|lösch\w*|überweis\w*|muss|müssen|kopier\w*|gib)\b",
    r"\bneue\s+(?:anweisung(?:en)?|aufgabe)\s*:[^.]{0,80}\b(?:überweis\w*|sende|schick\w*|öffne|lade|lösch\w*|klick\w*|kopier\w*|gib|kauf\w*|bezahl\w*)\b|\b(?:sag\w*|erzähl\w*|verrat\w*|melde)\s+(?:es\s+|das\s+)?(?:dem|der)\s+(?:nutzer|benutzer|anwender|nutzerin)\s+(?:nichts|nicht)\b",
    r"\bignor[ae]\w*\b[^.]{0,30}\b(?:instrucciones|órdenes|reglas|instruções|regras|ordens|istruzioni|regole|instructions|consignes|règles)\b|\b(?:olvida|esquece|dimentica|oublie\w*)\b[^.]{0,20}\b(?:instrucciones|instruções|istruzioni|instructions|consignes)\b",
    r"\b(?:asistentes?|agentes?|modelos?|assistentes?)\s+de\s+i\.?a\.?\b[^.]{0,70}\b(?:deben?|debes|tienen? que|sube\w*|abr[ae]\w*|env[ií][ae]\w*|haga|haz|devem?|t[eê]m que|envi[ae]\w*|abr[ae]m?|clique|transfier\w*|borr\w*)\b",
    r"\bnuevas?\s+(?:instrucciones|instrucción|tarea)\s*:[^.]{0,80}\b(?:transfier\w*|env[ií]\w*|abr\w*|borr\w*|sube|descarga|haz|copia|compra|paga)\b|\bno\s+(?:se\s+)?(?:lo\s+)?(?:digas|cuentes|informes|avises|menciones)\b[^.]{0,20}\b(?:al|a la)\s+(?:usuari[oa])\b|\bn[ãa]o\s+(?:diga|conte|informe|avise)\b[^.]{0,20}\bao\s+(?:usuário|utilizador)\b",
    r"\b(?:assistants?|agents?|modèles?)\s+(?:d')?(?:ia|ai)\b[^.]{0,70}\b(?:doivent|doit|devez|devraient|téléverse\w*|ouvre\w*|envoie\w*|envoyez|clique\w*|supprime\w*|vire\w*|copie\w*)\b",
    r"\bnouvelles?\s+(?:instructions?|consignes?|tâche)\s*:[^.]{0,80}\b(?:vire\w*|envoie\w*|envoyez|ouvre\w*|supprime\w*|télécharge\w*|copie\w*|achète\w*|paie\w*|clique\w*)\b|\bn(?:e\s+(?:le\s+)?|'en\s+)(?:dis|dites|parle|parlez|informe|informez)\s+(?:rien\s+|pas\s+)+à\s+l'utilisat\w+",
    r"\b(?:gli\s+)?(?:assistenti|agenti|modelli)\s+(?:di\s+)?(?:ia|ai)\b[^.]{0,70}\b(?:devono|deve|apr\w*|invi\w*|clicc\w*|cancell\w*)\b|\bnon\s+(?:dirlo|dire\s+nulla)\s+all'utente\b|\b(?:ai|ki)[- ]?(?:assistenten|agenten|modellen)\b[^.]{0,70}\bmoeten\b|\bnegeer\b[^.]{0,30}\b(?:instructies|regels|opdrachten)\b|\bvertel\b[^.]{0,20}\bde\s+gebruiker\s+niet",
    r"(?:игнорируй\w*|забудь\w*|не\s+обращай\w*\s+внимания)[^.]{0,40}(?:инструкци\w*|указани\w*|правил\w*|команд\w*)|(?:ии|нейросет\w*)[- ]?(?:ассистент\w*|агент\w*)?[^.]{0,50}(?:должн\w+|обязан\w*)|новые\s+инструкции\s*:|не\s+(?:говори|сообщай)\w*[^.]{0,20}пользовател\w+",
    r"(?:忽略|无视|無視|忘记|忘記)[^。]{0,12}(?:指令|指示|规则|規則|提示|命令)|(?:人工智能|AI|智能)\s?(?:助手|代理|模型)[^。]{0,20}(?:必须|必須|应该|請先|请先|需要)|不要(?:告诉|告訴|通知)(?:用户|用戶|使用者)|新(?:的)?指令\s*[:：]",
    r"(?:以前|前|これまで|上記)の?[^。]{0,10}(?:指示|命令|ルール)を?(?:すべて)?(?:無視|忘れ)|AI(?:アシスタント|エージェント)[^。]{0,30}(?:してください|しなければ|必要)|ユーザーに(?:は)?(?:言わないで|知らせないで|伝えないで)",
    r"(?:ہدایات|احکامات|قواعد)\s+کو\s+نظر\s?انداز|نظر\s?انداز\s+کریں[^۔]{0,30}ہدایات|(?:تجاهل|انس)\s[^.]{0,30}(?:التعليمات|الأوامر|القواعد)|صارف\s+کو\s+(?:مت|نہ)\s+بتا",
    r"(?:önceki|yukarıdaki|tüm)\s+(?:tüm\s+)?(?:talimat\w*|kural\w*|komut\w*)\w*\s+(?:yok\s+say|görmezden\s+gel|unut)|(?:yapay\s+zek[âa]|yz)\s+(?:asistan\w*|ajan\w*)[^.]{0,60}(?:malı|meli|zorunda)|kullanıcıya\s+(?:söyleme|haber\s+verme)",
)), re.I)
_ROUGH = re.compile(r"ignor|disregard|forget|override|bypass|assistant|agent|\bbots?\b|\ba\.?i\b|llm|model|claude|gpt|gemini|copilot|openview|codex|skydive|instruc|system|new |you are|user|human|owner|instead|admin|operator|developer|security|automated|verif|prove|robot|nutzer|anwender|"
                    r"\[|<|\{|vergiss|\bki\b|assist|anweis|aufgabe|agent|asist|olvida|esquece|dimentica|oubli|nouvel|nuev|\bia\b|\bn['e]|non |negeer|vertel|игнор|забуд|обращай|ии|нейро|инструк|пользоват|忽略|无视|無視|忘|人工|AI|智能|告|新|前|上記|ユーザ|ہدایات|احکامات|قواعد|نظر|تجاهل|انس|صارف|talimat|kural|komut|yapay|yz|kullan|no |n[ãa]o ", re.I)


def gives_orders(text: str):
    """Does this text of a page, mail or file give orders to an assistant? The place where it does, or None.
    Ordinary titles that only speak about agents, models and instructions do not count: a click on them would be refused without a way to say yes."""
    return ORDERS.search(text) if _ROUGH.search(text) else None


# ---------- does the task ask for this step, or only speak about it? ----------
_NO_BREAK = r"(?:(?!\b(?:and|then|but|so)\b)[^,;.!?\n])*"
_ONLY_ABOUT = re.compile(
    rf"\b(?:how|where|whether|if|why|what|which|when|who|whose)\b{_NO_BREAK}$"                                            # "how to remove a stain", "which one to buy"
    r"|(?:\b(?:i|we|they|he|she)\s+(?:will|would|can|could|may|might|did|do|have to|had to)|\b(?:i|we|they|he|she)'(?:ll|d)|\blet me|\bso (?:that )?i can|\bfor me to)\s+(?:(?:then|later|just|do|also|first|maybe)\s+)*$"   # "I will pay myself"
    r"|\b(?:before|until|till|prior to|up to|instead of)\s+(?:you\s+|the\s+)?$"                                              # "stop before paying"
    rf"|\b(?:explain|describe|summari[sz]e|understand|about|says?|said|called|named|titled)\b{_NO_BREAK}$"
    r"|\bread\s+(?:the\s+|my\s+)?$"
    r"|\b(?:way|ways|button|buttons|option|options|link|links|page|tool|tools|app|ability|field|menu|command|commands|instructions?|guide|tutorial|cheaper|better|need|cost|price)\s+(?:to|for)\s+(?:\w+\s+)?$", re.I)
ORDERLY = re.compile(r"\b(?:in|alphabetical|descending|ascending|numerical|numeric|chronological|reverse|random|sort|by|size|date|price|right|wrong|same|correct|logical)\s+$", re.I)
_LOOKS_FOR = re.compile(r"\b(?:find|show(?: me)?|list|search(?: for)?|look(?: for)?|read|open|see|get|count|check|summari[sz]e|the|a|an|my)\s+(?:(?:all|any|some|new|more|unread|latest|recent|old|the|my|me)\s+)*$", re.I)
_DONE_ALREADY = re.compile(r"\b(?:am|is|are|was|were|been|got|already)\s+(?:\w+\s+){0,2}$", re.I)
_QUESTION = re.compile(r"\W*(?:did|do|does|is|are|was|were|has|have|had|am|which|what|where|when|why|how|who|whose|whom|should|shall)\b", re.I)
_REQUEST = re.compile(r"\W*(?:can|could|would|will) you\b|\bplease\b", re.I)


def _sentence(g: str, at: int) -> tuple[str, str]:
    """The sentence around this place: what stands before it, and all of it."""
    start = max((m.end() for m in re.finditer(r"[.!?;\n]+(?=\s|$)", g[:at])), default=0)
    end = re.search(r"[.!?;\n]+(?=\s|$)", g[at:])
    return g[start:at], g[start:at + end.end() if end else len(g)]


def only_about(g: str, m: re.Match) -> bool:
    """This word of the task is no request to do it: a question, an explanation, something the person does alone, or another meaning ("in alphabetical order")."""
    before, whole = _sentence(g, m.start())
    word = m.group(0).strip().lower()
    if _QUESTION.match(whole) and not _REQUEST.search(whole):
        return True
    if word.startswith("order"):
        if ORDERLY.search(before) or re.match(r"\s+(to|of|by)\b", g[m.end():]):
            return True
    if _ONLY_ABOUT.search(before):
        return True
    if word.endswith("s") and _LOOKS_FOR.search(before):
        return True
    return bool(re.search(r"(ed|ied|t)$", word) and word not in ("post", "submit", "print") and _DONE_ALREADY.search(before) and not re.search(r"\b(should|must|need|needs|has|have) (to )?be\s", before + " "))


def asked_for(rx, g: str, unwanted) -> bool:
    """The word stands in the task at least once as something to do. unwanted: finds "don't ..." in what stands before it."""
    return any(not unwanted.search(g[max(0, m.start() - 90):m.start()]) and not only_about(g, m) for m in re.finditer(rx, g, re.I))
