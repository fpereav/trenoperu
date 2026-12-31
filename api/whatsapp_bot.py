"""WhatsApp bot for TRENO: answers frequent questions through the Meta WhatsApp Cloud API.

Meta calls /api/whatsapp. GET verifies the webhook, POST delivers messages. The bot needs no paid
service: it answers with a menu, keywords and a search over the live catalog (only products on
sale), and hands the chat to a person when it cannot help.
"""
import hashlib
import hmac
import json
import os
import re
import sys
import time
import traceback
import unicodedata
import urllib.error
import urllib.request

SITE_URL = os.environ.get("SITE_URL", "https://trenoperu.vercel.app").rstrip("/")
GRAPH_VERSION = os.environ.get("WHATSAPP_GRAPH_VERSION", "v23.0")
MAX_WEBHOOK_BYTES = 200_000
MAX_CUSTOMER_TEXT = 1500
MAX_PRODUCTS_SHOWN = 4
# Per customer: more than this in an hour hands the chat to a person.
MESSAGES_PER_PHONE_PER_HOUR = 20
HANDOFF_HOURS = 12
# The same reply is not sent twice within this many minutes (e.g. the customer sends the ad text too).
REPEAT_MINUTES = 10
# Customers often send several messages at once ("Hola, quiero…", "Precio", "Saludos desde Piura").
# The bot waits this long, then answers them together in one reply.
BURST_SECONDS = 4
BURST_MINUTES = 2
PHONE_RE = re.compile(r"^[0-9]{6,20}$")
# Customers with a WhatsApp username come without a phone: Meta gives a business-scoped user ID instead.
USER_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{5,127}$")
MEDIA_NAMES = {"image": "una foto", "document": "un documento", "audio": "un audio", "video": "un video",
               "location": "su ubicación", "contacts": "un contacto"}
MEDIA_KINDS = ("image", "document", "audio", "video", "location", "contacts")

# ---------- texts ----------

MENU = (
    "¡Hola! 👋 Bienvenido a *TRENO Perú*. Elige una opción:\n\n"
    "1️⃣ Productos y precios\n"
    "2️⃣ Descuentos\n"
    "3️⃣ Formas de pago\n"
    "4️⃣ Delivery\n"
    "5️⃣ Hablar con un asesor\n\n"
    "También puedes escribir el producto que buscas, por ejemplo: *chaleco*, *kettlebell* o *bandas*.\n"
    f"🛒 Tienda: {SITE_URL}"
)
PAYMENT = (
    "💳 *Formas de pago*\n\n"
    "• *Yape o Plin* al *957 503 022* a nombre de *Fernando Perea*. También ves el QR al confirmar tu pedido en la web.\n"
    "• *Tarjeta de crédito o débito:* link.mercadopago.com.pe/trenoperu (ingresa el total de tu pedido).\n"
    "• *Recojo en tienda (San Borja):* también aceptamos efectivo.\n\n"
    "Después de pagar, envíanos por aquí la captura de tu pago junto con tu *número de pedido*."
)
DELIVERY = (
    "🚚 *Delivery, envíos y recojo*\n\n"
    "• *Delivery en Lima:* lo hace una empresa externa. El costo depende de tu distrito y lo coordinamos por este WhatsApp.\n"
    "• *Provincias:* hacemos envíos a todo el Perú. El costo lo coordinamos por este WhatsApp.\n"
    "• *Recojo en tienda:* en *San Borja, Lima*. Te escribimos por aquí para coordinar la dirección exacta y la hora.\n\n"
    "Los precios de los productos no incluyen el delivery ni el envío: *el delivery o el envío lo pagas al recibir tu pedido*."
)
HOW_TO_BUY = (
    "🛒 *Cómo comprar*\n\n"
    f"1️⃣ Entra a {SITE_URL} y agrega tus productos al carrito.\n"
    "2️⃣ Elige delivery o recojo en tienda y confirma tu pedido.\n"
    "3️⃣ Paga con Yape o Plin al *957 503 022* a nombre de *Fernando Perea* (o con el QR que aparece), o con tarjeta en link.mercadopago.com.pe/trenoperu ingresando el total de tu pedido. En recojo también aceptamos efectivo.\n"
    "4️⃣ Envíanos por aquí la captura de tu pago con tu *número de pedido*."
)
HANDOFF_TEXT = "Listo 🙌 Un asesor de TRENO te responderá por aquí lo antes posible."
HANDOFF_WAIT = "Ya le avisamos a un asesor 🙌 Te responderá por aquí en breve."
# Owner alerts for every chat: a new conversation (bot answering), or a customer writing while with an adviser.
NEW_CHAT_MINUTES = 30
NEW_CHAT_ALERT = "💬 nuevo mensaje (el bot le está respondiendo)"
WAITING_ALERT_MINUTES = 5
WAITING_ALERT = "💬 te escribió (está esperando a un asesor)"
MEDIA_TEXT = (
    "¡Gracias! Recibimos tu archivo. Si es tu comprobante de pago, recuerda indicarnos tu número de pedido. "
    "Un asesor lo revisará y te responderá por aquí."
)
FALLBACK = (
    "No encontré eso 🤔. Escribe el *número* de una opción o el nombre del producto:\n"
    "1️⃣ Productos  2️⃣ Descuentos  3️⃣ Pagos  4️⃣ Delivery  5️⃣ Hablar con un asesor"
)
NOT_AVAILABLE = (
    "Por ahora no tenemos ese producto disponible 😕. Escribe *1* para ver lo que tenemos en stock "
    "o *5* para hablar con un asesor."
)
FOOTER = "Escribe *inicio* para ver más opciones."

# ---------- understanding the customer ----------

# Phrases that need a person: orders, payments made, complaints, custom quotes.
HANDOFF_PHRASES = (
    "asesor", "asesora", "humano", "una persona", "persona real", "hablar con", "operador", "encargado",
    "encargada", "vendedor", "vendedora", "atiendame", "atencion personal",
    "mi pedido", "numero de pedido", "nro de pedido", "n de pedido", "pedido numero", "pedido nro",
    "ya pague", "ya yapee", "ya plinee", "ya transferi", "le yapee", "te yapee", "les yapee", "comprobante",
    "voucher", "constancia", "reclamo", "queja", "devolucion", "devolver", "garantia", "cambiar mi",
    "cambio de", "factura", "boleta", "por mayor", "al por mayor", "mayorista", "cotizacion", "cotizar",
    "armar un pack", "armar pack", "pack personalizado", "pack a medida", "no llego", "no me llego",
    "cuando llega mi", "estado de mi", "nunca recibi", "nunca llego",
    # Trust and cash-on-delivery questions: a person answers them.
    "contraentrega", "contra entrega", "contraenterga", "pago contra", "pagar contra", "pago al recibir",
    "pagar al recibir", "pagar cuando llegue", "pago cuando llegue", "estafa", "estafaron", "estafado",
    "estafada", "estafadores", "confiable", "confiables", "es seguro", "son seguros", "son reales",
)
# Phrases that ask for an adviser (the first lines of HANDOFF_PHRASES).
ADVISER_PHRASES = HANDOFF_PHRASES[:HANDOFF_PHRASES.index("mi pedido")]
TOPICS = (
    ("payment", ("pago", "pagar", "pagos", "yape", "plin", "efectivo", "tarjeta", "tarjetas", "credito", "debito", "visa", "mastercard", "mercado pago", "mercadopago", "transferencia", "deposito",
                 "qr", "metodo de pago", "medios de pago", "formas de pago", "cash")),
    ("delivery", ("delivery", "envio", "envios", "envian", "enviar", "envias", "despacho", "provincia",
                  "provincias", "shalom", "distrito", "costo de envio", "hacen envios", "llevan", "mandan")),
    ("pickup", ("recojo", "recoger", "recogerlo", "tienda fisica", "direccion", "ubicacion", "ubicados",
                "donde estan", "donde quedan", "san borja", "local", "horario", "atienden")),
    ("packs", ("pack", "packs", "combo", "combos", "promocion", "promociones", "promo", "promos",
               "descuento", "descuentos", "oferta", "ofertas")),
    ("buy", ("comprar", "compro", "como hago", "hacer un pedido", "hacer pedido", "como pido", "ordenar",
             "carrito", "pedir")),
    ("catalog", ("productos", "catalogo", "precios", "lista", "que venden", "que tienen", "stock",
                 "disponible", "disponibles", "tienen de todo")),
)
GREETINGS = ("hola", "buenas", "buenos dias", "buenas tardes", "buenas noches", "info", "informacion",
             "menu", "inicio", "ayuda", "hi", "hello", "alo", "consulta", "una consulta")
# Written alone, these give a chat that was handed to a person back to the bot.
RESUME_WORDS = ("inicio", "menu", "menu principal", "ver menu")
MENU_NUMBERS = {"1": "catalog", "2": "packs", "3": "payment", "4": "delivery", "5": "human"}

# Customer word -> words to look for in product names and categories.
SYNONYMS = {
    "kettlebell": ("kettlebell", "rusa"), "kettle": ("kettlebell", "rusa"), "rusa": ("kettlebell", "rusa"),
    "mancuerna": ("mancuerna",), "pesa": ("mancuerna", "kettlebell", "rusa"), "pesas": ("mancuerna", "kettlebell", "rusa"),
    "chaleco": ("chaleco",), "tobillera": ("tobillera",), "tobilleras": ("tobillera",),
    "banda": ("banda", "tubo"), "liga": ("banda", "tubo"), "elastico": ("banda", "tubo"), "resistencia": ("banda", "tubo"),
    "tubo": ("tubo",), "mat": ("mat",), "colchoneta": ("mat",), "yoga": ("mat",), "tapete": ("mat",),
    "soga": ("soga",), "cuerda": ("soga",), "saltar": ("soga",), "step": ("step",), "stepper": ("step",),
    "trx": ("trx",), "suspension": ("trx",), "guante": ("guante",), "box": ("guante",), "boxeo": ("guante",),
    "rueda": ("rueda",), "abdominal": ("rueda",), "abdominales": ("rueda",), "abs": ("rueda",),
    "carver": ("carver",), "hierro": ("hierro",), "vinilo": ("vinilo",), "caucho": ("caucho",),
}


def fold(text):
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"([a-zñ])\1{2,}", r"\1", text)  # "preciooo" -> "precio"
    return " ".join(re.sub(r"[^a-z0-9ñ ]+", " ", text).split())


def singular(word):
    # "colores" -> "color", "guantes" -> "guante", "pesas" -> "pesa"
    if len(word) > 4 and word.endswith("es") and word[-3] in "lrndzj":
        return word[:-2]
    if len(word) > 3 and word.endswith("s"):
        return word[:-1]
    return word


def has_phrase(text, phrases):
    padded = f" {text} "
    return any(f" {phrase} " in padded for phrase in phrases)


def money(value):
    return f"S/ {value:g}" if value == int(value) else f"S/ {value:.2f}"


def product_words(product):
    return {singular(w) for w in fold(product["name"] + " " + product["cat"]).split()}


def find_products(text, products):
    """Products matching the most product words the customer wrote. Packs go after single items."""
    wanted = []
    for word in text.split():
        targets = set(SYNONYMS.get(word, ())) | set(SYNONYMS.get(singular(word), ()))
        if targets:
            wanted.append({singular(t) for t in targets})
    if not wanted:
        return [], False
    scored = []
    for position, p in enumerate(products):
        words = product_words(p)
        score = sum(1 for targets in wanted if targets & words)
        if score:
            scored.append((score, fold(p["cat"]) == "packs", position, p))
    if not scored:
        return [], True
    best = max(item[0] for item in scored)
    top = sorted((item for item in scored if item[0] == best), key=lambda item: item[1:3])
    return [item[3] for item in top], True


def product_card(p):
    lines = [f"*{p['name']}*"]
    if p.get("variants"):
        options = []
        for v in p["variants"]:
            label = f"{v['label']} {money(v['price'])}"
            options.append(label + (" (últimas unidades)" if v.get("low") else ""))
        lines.append("Opciones: " + ", ".join(options))
    else:
        price = money(p["price"])
        if p.get("discountPercent"):
            price += f" (antes {money(p['listPrice'])})"
        lines.append(price + (" · últimas unidades" if p.get("low") else ""))
    if p.get("colors"):
        lines.append("Colores: " + ", ".join(p["colors"]))
    lines.append(f"{SITE_URL}/producto/{p['id']}")
    return "\n".join(lines)


CATEGORY_HEADER = "🏋️ *¿Qué tipo de producto buscas?*"
CATEGORY_ICONS = {"pesas": "🏋️", "resistencia": "🟢", "funcional": "🤸", "accesorios": "🎒", "cardio": "🏃",
                  "yoga": "🧘", "box": "🥊", "packs": "🎁"}
MAX_COMPACT_PRODUCTS = 10


def categories(products):
    """Categories with stock, in catalog order, packs first."""
    order = []
    for p in products:
        if p["cat"] not in order:
            order.append(p["cat"])
    return sorted(order, key=lambda cat: fold(cat) != "packs")


def product_line(p):
    prefix = "desde " if p.get("variants") and p.get("priceFrom") else ""
    return f"• *{p['name']}*: {prefix}{money(p['price'])}\n  {SITE_URL}/producto/{p['id']}"


def products_answer(found):
    if len(found) <= MAX_PRODUCTS_SHOWN:
        body = "\n\n".join(product_card(p) for p in found)
    else:
        shown = found[:MAX_COMPACT_PRODUCTS]
        body = "\n".join(product_line(p) for p in shown)
        if len(found) > len(shown):
            body += f"\n\nTenemos {len(found) - len(shown)} opción(es) más en {SITE_URL}"
    return body + "\n\nLos precios no incluyen delivery. " + FOOTER


def keycap(number):
    """1 -> 1️⃣, 10 -> 🔟, 12 -> 1️⃣2️⃣"""
    if number == 10:
        return "🔟"
    return "".join(d + "\ufe0f\u20e3" for d in str(number))


def display_name(cat):
    """The website calls them Packs; the bot shows them as Descuentos."""
    return "Descuentos" if fold(cat) == "packs" else cat


def catalog_answer(products):
    """First step of option 1: the customer picks a category instead of getting the whole catalog."""
    if not products:
        return "Ahora mismo estamos reponiendo stock. Escribe *5* para hablar con un asesor."
    lines = [CATEGORY_HEADER, "Escribe el número:\n"]
    for number, cat in enumerate(categories(products), start=1):
        icon = CATEGORY_ICONS.get(fold(cat), "•")
        lines.append(f"{keycap(number)} {icon} {display_name(cat)}")
    lines.append(f"\n{keycap(0)} Volver al menú")
    return "\n".join(lines)


def category_answer(cat, products):
    items = [p for p in products if p["cat"] == cat]
    icon = CATEGORY_ICONS.get(fold(cat), "•")
    lines = [f"{icon} *{display_name(cat)}*\n"] + [product_line(p) for p in items]
    lines.append("\nEscribe el nombre de un producto para ver opciones y colores.")
    lines.append("Escribe *1* para ver otra categoría o *inicio* para volver.")
    lines.append("Los precios no incluyen delivery.")
    return "\n".join(lines)


def category_named(clean, products):
    """The category the customer named, if the message is just a category name ("pesas", "ver cardio")."""
    words = [singular(w) for w in clean.split() if w not in ("ver", "categoria", "de", "los", "las", "quiero")]
    if len(words) != 1:
        return None
    return next((cat for cat in categories(products) if words[0] in (singular(fold(cat)), singular(fold(display_name(cat))))), None)


def packs_answer(products):
    packs = [p for p in products if fold(p["cat"]) == "packs"]
    lines = ["🎁 *Descuentos*"]
    for p in packs:
        lines.append(product_line(p))
    if not packs:
        lines.append("Ahora mismo no tenemos packs armados en stock.")
    lines.append("\nTambién *armamos packs a pedido*: dinos qué productos quieres combinar "
                 "y un asesor te confirma el precio.")
    return "\n".join(lines)


# ---------- click-to-WhatsApp ads ----------

# Each ad pre-fills a message such as "Hola, quiero la rueda abdominal. ¿Precio de hoy y delivery?".
# The bot names that product straight away, gives today's price and asks for the district or city.
AD_INCLUDES = {
    "PACKGL": "tobilleras + 5 ligas de resistencia",
    "PACKCH": "chaleco con peso + tobilleras",
}
AD_GREETING = "hola gracias por escribir a treno"
QUOTE_QUESTION = "¿Te lo separamos? 🙌"
QUOTE_YES = (
    "¡Genial! 🙌 Para separarlo:\n\n"
    "1️⃣ Paga con *Yape o Plin* al *957 503 022* (Fernando Perea) o con *tarjeta* en link.mercadopago.com.pe/trenoperu.\n"
    "2️⃣ Envíanos por aquí la *captura del pago*, el *peso y color* que prefieres y tu *dirección* "
    "(o la agencia Shalom si es provincia).\n\n"
    "Apenas lo recibamos te confirmamos el envío 🚚"
)
QUOTE_NO = "Entendido 👍 ¿Te ayudo con algo más? Elige una opción:" + MENU[MENU.index("\n\n"):]
QUOTE_YES_WORDS = ("si", "sii", "siii", "ya", "ok", "oki", "okey", "dale", "claro", "listo", "separalo", "separamelo",
                   "quiero", "va", "bueno", "perfecto", "porfa", "por")
QUOTE_NO_PHRASES = ("no", "nop", "nope", "noo", "ahora no", "despues", "luego", "mas tarde", "lo pienso",
                    "lo voy a pensar", "todavia no", "aun no", "otro dia")
AD_QUESTION = "📍 *¿En qué distrito o ciudad estás?*"
AD_DISTRICT_THANKS = (
    "¡Gracias! 🙌 Un asesor te confirma por aquí el costo del delivery y tu pedido en unos minutos."
)
AD_PAYMENT = "💳 Aceptamos tarjeta, Yape y Plin."
# Approximate Lima delivery price by zone (from San Borja). Name shown -> other ways customers write it.
DELIVERY_ZONES = (
    (10, {"San Borja": (), "Surquillo": (), "San Isidro": (), "Surco": ("santiago de surco",), "San Luis": (),
          "La Victoria": (), "Miraflores": (), "Lince": ()}),
    (15, {"La Molina": (), "Ate": ("ate vitarte", "vitarte"), "Santa Anita": (), "El Agustino": (), "Barranco": (),
          "Chorrillos": (), "San Juan de Miraflores": ("sjm",), "Lima Cercado": ("lima cercado", "cercado de lima", "cercado", "lima"),
          "Breña": (), "Jesús María": (), "Pueblo Libre": (), "Magdalena": ("magdalena del mar",),
          "San Miguel": (), "Rímac": ()}),
    (20, {"San Juan de Lurigancho": ("sjl",), "Villa María del Triunfo": ("vmt",), "Villa El Salvador": (),
          "Los Olivos": (), "San Martín de Porres": ("smp",), "Independencia": (), "Comas": (), "Callao": (),
          "Bellavista": (), "La Perla": (), "Carmen de la Legua": (), "La Punta": ()}),
    (28, {"Puente Piedra": (), "Carabayllo": (), "Ventanilla": (), "Mi Perú": (), "Ancón": (), "Chaclacayo": (),
          "Chosica": ("lurigancho chosica", "lurigancho"), "Cieneguilla": (), "Pachacámac": (), "Lurín": (),
          "Punta Hermosa": (), "Punta Negra": (), "San Bartolo": (), "Santa María del Mar": (), "Pucusana": (),
          "Santa Rosa": ()}),
)
DISTRICT_PRICES = {}
for _price, _names in DELIVERY_ZONES:
    for _name, _aliases in _names.items():
        for _alias in (fold(_name),) + _aliases:
            DISTRICT_PRICES[_alias] = (_name, _price)


# Shalom shipping to provinces (to the agency the customer picks), approximate, for the ad products'
# smallest option. Other products or heavier options: a person quotes.
PROVINCE_SHIPPING = {"RUEABD": 16, "PACKGL": 16, "PACKCH": 21}
PROVINCES = {
    "Amazonas": (), "Chachapoyas": (), "Áncash": ("ancash",), "Huaraz": (), "Chimbote": (), "Apurímac": ("apurimac",),
    "Abancay": (), "Andahuaylas": (), "Arequipa": (), "Ayacucho": ("huamanga",), "Cajamarca": (), "Jaén": ("jaen",),
    "Cusco": ("cuzco",), "Huancavelica": (), "Huánuco": ("huanuco",), "Tingo María": ("tingo maria",), "Ica": (),
    "Chincha": (), "Pisco": (), "Nazca": ("nasca",), "Junín": ("junin",), "Huancayo": (), "Tarma": (),
    "La Merced": (), "Satipo": (), "La Libertad": (), "Trujillo": (), "Lambayeque": (), "Chiclayo": (),
    "Loreto": (), "Iquitos": (), "Madre de Dios": (), "Puerto Maldonado": (), "Moquegua": (), "Ilo": (),
    "Pasco": ("cerro de pasco",), "Piura": (), "Sullana": (), "Talara": (), "Puno": (), "Juliaca": (),
    "San Martín": ("san martin",), "Tarapoto": (), "Moyobamba": (), "Tacna": (), "Tumbes": (), "Ucayali": (),
    "Pucallpa": (), "Huacho": (), "Huaral": (), "Barranca": (), "Cañete": ("canete", "san vicente de canete"),
}
PROVINCE_NAMES = {}
for _name, _aliases in PROVINCES.items():
    for _alias in (fold(_name),) + _aliases:
        PROVINCE_NAMES[_alias] = _name
# Questions about the options of a product: weights, colors, sizes.
OPTION_WORDS = ("peso", "pesos", "kilo", "kilos", "kg", "kgs", "kilogramo", "kilogramos", "cuanto pesa",
                "color", "colores", "talla", "tallas", "medida", "medidas", "tamano", "tamanos", "modelo",
                "modelos", "opcion", "opciones", "variante", "variantes")
# "¿Ya viene con el peso incluido o hay que comprar aparte?"
INCLUDED_PHRASES = ("incluido", "incluida", "incluidos", "incluidas", "incluye", "incluyen", "viene con", "vienen con",
                    "trae", "traen", "aparte", "por separado", "adicional")
# What each ad product brings, said plainly for that question.
INCLUDED_TEXT = {
    "PACKCH": "el chaleco ya trae su peso y las tobilleras también traen el suyo",
    "PACKGL": "las tobilleras con peso + 5 ligas de resistencia",
    "RUEABD": "la rueda abdominal + el mat para tus rodillas",
}
# "¿Cuál es el precio?" after the product card (not the delivery price).
PRICE_PHRASES = ("precio", "precios", "cual es el precio", "que precio", "cuanto cuesta", "cuanto sale", "cuanto es",
                 "cuanto vale", "cuanto esta", "costo", "valor")


def province_in(clean):
    """Province or city outside Lima the customer wrote, or None. Lima districts are checked first."""
    found = [alias for alias in PROVINCE_NAMES if has_phrase(clean, (alias,))]
    return PROVINCE_NAMES[max(found, key=len)] if found else None


def chosen_variant(product, clean):
    """The option the customer named ("15 kg", "el de 20"), else the first (cheapest) one, else None."""
    variants = product.get("variants") or []
    numbers = re.findall(r"\b(\d+)\s*(?:k\b|kg|kgs|kilo|kilos)?\b", clean)
    for number in numbers:
        for v in variants:
            if fold(v["label"]).split()[:1] == [number]:
                return v
    return variants[0] if variants else None


def included_answer(product):
    """Everything comes in the pack, then its options and the district question."""
    head = f"¡Sí! 🙌 Ya viene todo incluido, no tienes que comprar nada aparte: {INCLUDED_TEXT[product['id']]}.\n\n"
    return head + options_answer(product).replace("¡Sí! 🙌 ", "", 1)


def options_answer(product):
    """All options of a product with prices and colors, then the district question again."""
    variants = product.get("variants") or []
    if variants:
        lines = [f"¡Sí! 🙌 *{product['name']}* viene en:"]
        for v in variants:
            lines.append(f"• {v['label']}: *{money(v['price'])}*" + (" (últimas unidades)" if v.get("low") else ""))
    else:
        lines = [f"¡Sí! 🙌 *{product['name']}*: *{money(product['price'])}* (sin delivery)"]
    if product.get("colors"):
        lines.append("🎨 Colores: " + ", ".join(product["colors"]))
    lines.append(f"{SITE_URL}/producto/{product['id']}")
    ask = "Dime cuál prefieres y " if variants else ""
    lines.append(f"\n{ask}{AD_QUESTION} Así te paso el costo del delivery.")
    return "\n".join(lines)


def district_in(clean):
    """(district name, approximate delivery price) the customer wrote, or None. Longest name wins."""
    found = [alias for alias in DISTRICT_PRICES if has_phrase(clean, (alias,))]
    specific = [alias for alias in found if alias != "lima"] or found
    return DISTRICT_PRICES[max(specific, key=len)] if specific else None


def delivery_quote(product, place, clean=""):
    """Approximate delivery and total for a Lima district; a person then closes the sale."""
    name, price = place
    variant = chosen_variant(product, clean)
    item_price = variant["price"] if variant else product["price"]
    what = f" ({variant['label']})" if variant else ""
    return (
        f"🚚 Delivery a {name}: *aprox. {money(price)}* (pagas al recibir)\n"
        f"Total aprox.{what}: *{money(item_price + price)}*\n\n"
        f"{QUOTE_QUESTION} Responde *sí*."
    )


def province_quote(product, province, clean=""):
    """Approximate Shalom shipping and total to a province, or None when a person must quote it."""
    variants = product.get("variants") or []
    variant = chosen_variant(product, clean)
    if product["id"] not in PROVINCE_SHIPPING or (variant and variants and variant is not variants[0]):
        return None
    price = PROVINCE_SHIPPING[product["id"]]
    item_price = variant["price"] if variant else product["price"]
    what = f" ({variant['label']})" if variant else ""
    return (
        f"📦 Envío a {province} por *Shalom*: *aprox. {money(price)}*, a la agencia Shalom que elijas. "
        "Llega en 1 a 3 días aprox.\n"
        f"Total aprox.{what}: *{money(item_price + price)}*\n\n"
        f"{QUOTE_QUESTION} Responde *sí*."
    )


def place_quote(product, clean):
    """Delivery (Lima) or Shalom (province) quote for what the customer wrote, or None."""
    place = district_in(clean)
    province = province_in(clean)
    # "Lima" alone is Cercado, but "Huacho, Lima" or "Lima provincias" is a province.
    if province and (not place or (place[0] == "Lima Cercado" and "cercado" not in clean.split())):
        return province_quote(product, province, clean)
    return delivery_quote(product, place, clean) if place else None


# What the owner's alert says, by the bot's last answer.
def alert_reason(answer, text):
    if answer == QUOTE_YES:
        return "🛒 quiere comprar (aceptó el delivery)"
    if answer == AD_DISTRICT_THANKS:
        return f"📍 quiere delivery a provincia o a un lugar fuera de la tabla ({text.strip()[:40]})"
    if answer == HANDOFF_WAIT:
        return "⏰ sigue esperando a un asesor"
    return "🙋 pidió un asesor o tiene una pregunta que el bot no entiende"


AD_SIGNALS = ("quiero", "precio", "precio de hoy", "delivery", "cuanto", "cuesta", "info", "informacion")


def ad_product_id(clean):
    """The ad product a message asks for, or None."""
    words = {singular(w) for w in clean.split()}
    if "gluteo" in words or ("pierna" in words and "pack" in words):
        return "PACKGL"
    if "chaleco" in words and "tobillera" in words:
        return "PACKCH"
    if "rueda" in words and "carver" not in words:
        named_only = words <= {"rueda", "abdominal", "ancha", "extra", "la", "de", "una", "mat", "con", "y"}
        if named_only or has_phrase(clean, AD_SIGNALS):
            return "RUEABD"
    return None


def ad_answer(product, clean):
    """Product, today's price and the next step. Returns (reply, hand_to_person)."""
    lines = [f"🔥 *{product['name']}*"]
    if product["id"] in AD_INCLUDES:
        lines.append(f"Incluye: {AD_INCLUDES[product['id']]}")
    variants = product.get("variants") or []
    if variants:
        first = variants[0]
        lines.append(f"Precio: *{money(first['price'])}* ({first['label']})")
    else:
        lines.append(f"Precio: *{money(product['price'])}*")
    lines.append(f"{SITE_URL}/producto/{product['id']}")
    quote = place_quote(product, clean)
    if quote:
        lines.append(AD_PAYMENT)
        lines.append("\n" + quote)
        return "\n".join(lines), False
    lines.append("\n🚚 Delivery a Lima y provincias. El delivery lo pagas al recibir tu pedido.")
    lines.append(AD_PAYMENT)
    lines.append(f"\n{AD_QUESTION} Así te pasamos el costo del delivery.")
    return "\n".join(lines), False


def answer_for(text, products, last_reply=""):
    """Returns (reply, hand_to_person) for one customer message."""
    clean = fold(text)
    if not clean:
        return MENU, False
    if last_reply.startswith(CATEGORY_HEADER) and clean.isdigit():
        if clean == "0":
            return MENU, False
        cats = categories(products)
        if 1 <= int(clean) <= len(cats):
            return category_answer(cats[int(clean) - 1], products), False
        return catalog_answer(products), False
    ad_id = ad_product_id(clean)
    ad_product = next((p for p in products if p["id"] == ad_id), None) if ad_id else None
    if ad_product:
        return ad_answer(ad_product, clean)
    linked = re.search(r"/producto/([A-Za-z0-9]+)", last_reply)
    linked_product = next((p for p in products if linked and p["id"] == linked.group(1)), None)
    if linked_product and not (district_in(clean) or province_in(clean)):
        # Questions about the product just shown: what it includes, its price, its options.
        delivery_words = dict(TOPICS)["delivery"]
        if linked_product["id"] in INCLUDED_TEXT and has_phrase(clean, INCLUDED_PHRASES):
            return included_answer(linked_product), False
        if has_phrase(clean, PRICE_PHRASES) and not has_phrase(clean, delivery_words):
            return options_answer(linked_product), False
        if has_phrase(clean, OPTION_WORDS) and AD_QUESTION not in last_reply:
            return options_answer(linked_product), False
        if AD_QUESTION in last_reply and has_phrase(clean, delivery_words) and has_phrase(clean, PRICE_PHRASES) \
                and len(clean.split()) <= 6:
            # "¿Cuánto es el delivery?" without a place: the price depends on the district, ask again.
            # The product link stays in the reply so the district answer can still be quoted.
            return (f"El costo del delivery depende de tu zona 🚚\n{SITE_URL}/producto/{linked_product['id']}"
                    f"\n\n{AD_QUESTION}"), False
    if QUOTE_QUESTION in last_reply:
        # Answer to "¿Te lo separamos?": yes goes to an adviser, no gets a friendly way out.
        words = clean.split()
        if len(words) <= 6 and (has_phrase(clean, QUOTE_NO_PHRASES) or clean in ("gracias", "ok gracias")):
            return QUOTE_NO, False
        if len(words) <= 6 and (words[0] in QUOTE_YES_WORDS or has_phrase(clean, ("lo quiero", "separalo", "separamelo"))):
            return QUOTE_YES, True
    if AD_QUESTION in last_reply and clean not in MENU_NUMBERS and clean not in RESUME_WORDS:
        # The customer from an ad answers with their district or city: a person quotes the delivery.
        topic = next((name for name, words in TOPICS if has_phrase(clean, words)), None)
        asked = re.search(r"/producto/([A-Za-z0-9]+)", last_reply)
        product = next((p for p in products if asked and p["id"] == asked.group(1)), None)
        if topic in (None, "delivery", "pickup") or (product and (district_in(clean) or province_in(clean))):
            quote = place_quote(product, clean) if product else None
            if quote:
                return quote, False
            if product and has_phrase(clean, OPTION_WORDS) and not (district_in(clean) or province_in(clean)):
                return options_answer(product), False
            return AD_DISTRICT_THANKS, True
    named = category_named(clean, products)
    if named:
        return category_answer(named, products), False
    if clean in MENU_NUMBERS:
        topic = MENU_NUMBERS[clean]
    elif has_phrase(clean, HANDOFF_PHRASES):
        topic = "human"
    else:
        found, asked_product = find_products(clean, products)
        if found:
            return products_answer(found), False
        topic = next((name for name, words in TOPICS if has_phrase(clean, words)), None)
        if topic is None and asked_product:
            return NOT_AVAILABLE, False
        if topic is None and has_phrase(clean, GREETINGS):
            return MENU, False
    if topic == "human":
        return HANDOFF_TEXT, True
    if topic == "catalog":
        return catalog_answer(products), False
    if topic == "payment":
        return PAYMENT, False
    if topic == "delivery":
        return DELIVERY, False
    if topic == "pickup":
        return DELIVERY, False
    if topic == "packs":
        return packs_answer(products), False
    if topic == "buy":
        return HOW_TO_BUY, False
    # Not understood twice in a row: a person takes over.
    if last_reply == FALLBACK:
        return HANDOFF_TEXT, True
    if not last_reply:
        # A first message that is a real question (not just "hola") goes to a person, not the menu.
        if len(clean.split()) >= 5:
            return HANDOFF_TEXT, True
        return MENU, False
    return FALLBACK, False


# ---------- webhook security ----------

def signature_ok(raw_body, header):
    secret = os.environ.get("WHATSAPP_APP_SECRET", "").strip()
    if not secret or not header or not header.startswith("sha256="):
        print(f"whatsapp: missing signature or secret (secret length {len(secret)})")
        return False
    expected = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    if hmac.compare_digest(expected, header[len("sha256="):].strip()):
        return True
    # Meta App Secrets are 32 hex characters; the length helps spot a wrong value without revealing it.
    print(f"whatsapp: signature mismatch (secret length {len(secret)}, hex {all(c in '0123456789abcdef' for c in secret)})")
    return False


def verify_subscription(query):
    """Meta's GET handshake. Returns the challenge to echo, or None."""
    token = os.environ.get("WHATSAPP_VERIFY_TOKEN", "").strip()
    mode = query.get("hub.mode", [""])[0]
    given = query.get("hub.verify_token", [""])[0]
    challenge = query.get("hub.challenge", [""])[0]
    if token and mode == "subscribe" and hmac.compare_digest(given.encode(), token.encode()) and challenge:
        return challenge[:200]
    return None


# ---------- storage ----------

def save_message(conn, phone, role, body, wa_id=None):
    """Stores a message. Returns its id, or None if Meta already delivered this incoming one."""
    found = conn.run(
        "INSERT INTO wa_messages (phone, role, body, wa_id) VALUES (:phone, :role, :body, :wa_id) "
        "ON CONFLICT (wa_id) DO NOTHING RETURNING id",
        phone=phone, role=role, body=body[:4000], wa_id=wa_id,
    )
    return found[0][0] if found else None


def last_bot_reply(conn, phone, hours=24):
    found = conn.run(
        "SELECT body FROM wa_messages WHERE phone = :phone AND role = 'assistant' "
        "AND created_at > now() - make_interval(hours => :h) ORDER BY id DESC LIMIT 1",
        phone=phone, h=hours,
    )
    return found[0][0] if found else ""


def context_reply(conn, phone):
    """The bot's last reply that the customer may be answering.

    Usually the last day's. But a customer from an ad may answer "¿En qué distrito estás?" days later:
    if the bot's last message of the week asked that, it still counts, so the district gets its quote.
    """
    recent = last_bot_reply(conn, phone)
    if recent:
        return recent
    older = last_bot_reply(conn, phone, hours=24 * 7)
    return older if AD_QUESTION in older else ""


def burst(conn, phone):
    """The customer's texts since the bot's last reply (last few minutes), oldest first.

    Returns (first_id, last_id, joined_text); ids are None when there is nothing to answer.
    """
    rows = conn.run(
        "SELECT id, body FROM wa_messages WHERE phone = :phone AND role = 'user' "
        "AND id > coalesce((SELECT max(id) FROM wa_messages WHERE phone = :phone AND role = 'assistant'), 0) "
        "AND created_at > now() - make_interval(mins => :m) ORDER BY id",
        phone=phone, m=BURST_MINUTES,
    )
    texts = [(i, b) for i, b in rows if not (b.startswith("[") and b.endswith("]"))]
    if not texts:
        return None, None, ""
    return texts[0][0], rows[-1][0], "\n".join(b for _, b in texts)[:MAX_CUSTOMER_TEXT]


def newest_user_id(conn, phone):
    return conn.run("SELECT max(id) FROM wa_messages WHERE phone = :phone AND role = 'user'", phone=phone)[0][0]


def minutes_before(conn, phone, first_id):
    """Minutes between this burst and the customer's previous message, or None if none this week."""
    found = conn.run(
        "SELECT extract(epoch FROM (SELECT created_at FROM wa_messages WHERE id = :id) - max(created_at)) / 60 "
        "FROM wa_messages WHERE phone = :phone AND role = 'user' AND id < :id",
        phone=phone, id=first_id,
    )
    value = found[0][0] if found else None
    return None if value is None else float(value)


def sent_recently(conn, phone, body, minutes=REPEAT_MINUTES):
    """True if the bot already sent this exact text to this customer a few minutes ago."""
    return bool(conn.run(
        "SELECT 1 FROM wa_messages WHERE phone = :phone AND role = 'assistant' AND body = :body "
        "AND created_at > now() - make_interval(mins => :m) LIMIT 1",
        phone=phone, body=body[:4000], m=minutes,
    ))


def phone_lock(conn, phone, locked):
    """One message at a time per customer, so two messages sent together see each other's reply."""
    sql = "SELECT pg_advisory_lock(hashtext(:phone))" if locked else "SELECT pg_advisory_unlock(hashtext(:phone))"
    conn.run(sql, phone=phone)


def handed_off(conn, phone):
    return bool(conn.run("SELECT 1 FROM wa_handoffs WHERE phone = :phone AND until > now()", phone=phone))


def hand_off(conn, phone, reason):
    conn.run(
        "INSERT INTO wa_handoffs (phone, until, reason) VALUES "
        "(:phone, now() + make_interval(hours => :h), :reason) "
        "ON CONFLICT (phone) DO UPDATE SET until = EXCLUDED.until, reason = EXCLUDED.reason",
        phone=phone, h=HANDOFF_HOURS, reason=reason,
    )


def minutes_since_last(conn, phone):
    """Minutes since this customer's previous message, or None if none in the last week."""
    found = conn.run(
        "SELECT extract(epoch FROM now() - max(created_at)) / 60 FROM wa_messages "
        "WHERE phone = :phone AND role = 'user'",
        phone=phone,
    )
    value = found[0][0] if found else None
    return None if value is None else float(value)


def is_new_chat(gap, minutes):
    return gap is None or gap >= minutes


def too_many_from(conn, phone):
    count = conn.run(
        "SELECT count(*) FROM wa_messages WHERE phone = :phone AND role = 'user' "
        "AND created_at > now() - interval '1 hour'",
        phone=phone,
    )[0][0]
    return count > MESSAGES_PER_PHONE_PER_HOUR


def prune(conn):
    # Keep customer chats only for a week.
    conn.run("DELETE FROM wa_messages WHERE created_at < now() - interval '7 days'")
    conn.run("DELETE FROM wa_handoffs WHERE until < now() - interval '7 days'")


# ---------- WhatsApp sending ----------

def post_message(address_field, to, body):
    phone_id = os.environ["WHATSAPP_PHONE_NUMBER_ID"].strip()
    request = urllib.request.Request(
        f"https://graph.facebook.com/{GRAPH_VERSION}/{phone_id}/messages",
        data=json.dumps({
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            address_field: to,
            "type": "text",
            "text": {"preview_url": True, "body": body[:4000]},
        }).encode(),
        headers={
            "Authorization": "Bearer " + os.environ["WHATSAPP_TOKEN"].strip(),
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        response.read()



def notify_owner(phone, reason):
    """Push alert to the owner's Telegram when a chat needs a person. Never the customer's messages."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        missing = [name for name, value in (("TELEGRAM_BOT_TOKEN", token), ("TELEGRAM_CHAT_ID", chat_id)) if not value]
        print(f"whatsapp: telegram alert skipped, missing {missing}")
        return
    text = f"🔔 WhatsApp TRENO\nCliente …{phone[-4:]}: {reason}\nRespóndele en el WhatsApp 901."
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=json.dumps({"chat_id": chat_id, "text": text}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            response.read()
        print(f"whatsapp: telegram alert sent for …{phone[-4:]}")
    except urllib.error.HTTPError as error:
        # Telegram's reason (e.g. "chat not found"); it never contains the token.
        print(f"whatsapp: telegram alert failed {error.code}: {error.read()[:300]!r}")
    except Exception as error:
        # Only the error type: the request URL carries the bot token.
        print(f"whatsapp: telegram alert failed ({type(error).__name__})")

def send_whatsapp(to, body):
    # A phone number goes in "to"; a username customer's user ID goes in "recipient" ("to" as a fallback).
    fields = ("to",) if PHONE_RE.match(to) else ("recipient", "to")
    for i, field in enumerate(fields):
        try:
            post_message(field, to, body)
            if i:
                print(f"whatsapp: sent to user ID using '{field}'")
            return
        except urllib.error.HTTPError as error:
            # Meta's error body says why it refused (bad token, wrong number ID, recipient...); it holds no secrets.
            print(f"whatsapp: send with '{field}' failed {error.code}: {error.read()[:1000]!r}")
            if i == len(fields) - 1 or error.code != 400:
                raise


# ---------- message handling ----------

def reply_to(conn, phone, text, products_loader, send, gap=0):
    """Decides and sends the answer to one customer text. Returns what was sent, or None.

    gap: minutes since the customer's previous message (None = first one this week), for owner alerts.
    """
    if handed_off(conn, phone):
        clean = fold(text)
        # A new ad message ("Hola, quiero ... ¿Precio y delivery?") is a fresh question: the bot answers it.
        from_ad = bool(ad_product_id(clean)) and has_phrase(clean, ("precio",)) and has_phrase(clean, ("delivery",))
        if clean not in RESUME_WORDS and not from_ad:
            # Asking for an adviser again while waiting: say once that one is on the way.
            if (clean == "5" or has_phrase(clean, ADVISER_PHRASES)) and last_bot_reply(conn, phone) != HANDOFF_WAIT:
                print(f"whatsapp: …{phone[-4:]} asked again for an adviser, bot confirms")
                send(phone, HANDOFF_WAIT)
                save_message(conn, phone, "assistant", HANDOFF_WAIT)
                notify_owner(phone, alert_reason(HANDOFF_WAIT, text))
                return HANDOFF_WAIT
            print(f"whatsapp: …{phone[-4:]} is with a person, bot stays quiet")
            if is_new_chat(gap, WAITING_ALERT_MINUTES):
                notify_owner(phone, WAITING_ALERT)
            return None
        # The customer asked for the menu again: the bot takes the chat back.
        conn.run("DELETE FROM wa_handoffs WHERE phone = :phone", phone=phone)
        print(f"whatsapp: …{phone[-4:]} asked for the menu or sent an ad message, bot is back")
    if too_many_from(conn, phone):
        answer, to_person = HANDOFF_TEXT, True
    else:
        answer, to_person = answer_for(text, products_loader(), context_reply(conn, phone))
    if not to_person and sent_recently(conn, phone, answer):
        print(f"whatsapp: …{phone[-4:]} would get the same reply again, bot skips it")
        return None
    if to_person:
        hand_off(conn, phone, "el bot lo pasó a una persona")
    send(phone, answer)
    save_message(conn, phone, "assistant", answer)
    if to_person:
        notify_owner(phone, alert_reason(answer, text))
    elif is_new_chat(gap, NEW_CHAT_MINUTES):
        notify_owner(phone, NEW_CHAT_ALERT)
    return answer


def greet_unreadable(conn, phone, send, gap=0):
    """Welcomes a customer whose message Meta delivered without its content. Returns the menu, or None.

    With the number also in the WhatsApp Business app, a contact's first message can arrive as
    "unsupported" with no text. A chat with a person, or one the bot is already in, is left alone.
    """
    if handed_off(conn, phone) or context_reply(conn, phone):
        print(f"whatsapp: …{phone[-4:]} sent an unreadable message, chat already going, no menu")
        return None
    print(f"whatsapp: …{phone[-4:]} sent an unreadable message, bot sends the menu")
    send(phone, MENU)
    save_message(conn, phone, "assistant", MENU)
    if is_new_chat(gap, NEW_CHAT_MINUTES):
        notify_owner(phone, NEW_CHAT_ALERT)
    return MENU


def handle_webhook(payload, connect, products_loader, send=None):
    """Processes one Meta webhook delivery. Returns how many customer messages were handled."""
    send = send or send_whatsapp
    my_phone_id = os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "").strip()
    handled = 0
    waiting = {}  # phone -> id of its newest text in this delivery
    unreadable = {}  # phone -> (id, gap) of a message Meta delivered without its content
    conn = connect()
    try:
        for entry in payload.get("entry") or []:
            for change in entry.get("changes") or []:
                value = change.get("value") or {}
                if my_phone_id and (value.get("metadata") or {}).get("phone_number_id") != my_phone_id:
                    continue
                # Coexistence: the owner wrote from the WhatsApp Business app, so the bot steps aside.
                kinds = [k for k in ("messages", "message_echoes", "statuses", "history", "smb_app_state_sync")
                         if value.get(k)]
                print(f"whatsapp: webhook field {change.get('field')} with {kinds}")
                for status in value.get("statuses") or []:
                    # Delivery result of a message the bot sent; on failure Meta says why (code + title).
                    to = str(status.get("recipient_id") or status.get("recipient_user_id") or "")
                    errors = [
                        f"{e.get('code')} {e.get('title')}: {(e.get('error_data') or {}).get('details', '')}"[:300]
                        for e in status.get("errors") or []
                    ]
                    print(f"whatsapp: status {status.get('status')} for …{to[-4:]}"
                          + (f" errors {errors}" if errors else ""))
                    if status.get("status") == "failed" and to:
                        code = ((status.get("errors") or [{}])[0]).get("code", "")
                        notify_owner(to, f"⚠️ WhatsApp no entregó la respuesta del bot (error {code}). Respóndele tú.")
                for echo in value.get("message_echoes") or []:
                    to = str(echo.get("to") or echo.get("to_user_id") or "")
                    echo_text = fold(str((echo.get("text") or {}).get("body", "")))
                    if echo_text.startswith(AD_GREETING):
                        # Meta's automatic ad greeting, not the owner: the bot keeps the chat.
                        print(f"whatsapp: ad greeting to …{to[-4:]}, bot keeps the chat")
                        continue
                    if PHONE_RE.match(to) or USER_ID_RE.match(to):
                        print(f"whatsapp: owner replied to …{to[-4:]} from the app, bot steps aside")
                        hand_off(conn, to, "respondió el dueño desde la app")
                for message in value.get("messages") or []:
                    phone = str(message.get("from") or message.get("from_user_id") or "")
                    wa_id = str(message.get("id", ""))[:200]
                    if not (PHONE_RE.match(phone) or USER_ID_RE.match(phone)) or not wa_id:
                        # Shape only (letters/digits pattern), never the value itself.
                        shape = re.sub(r"[0-9]", "9", re.sub(r"[A-Za-z]", "a", phone))[:40]
                        contact_keys = sorted({k for c in value.get("contacts") or [] for k in c})
                        print(f"whatsapp: skipped {message.get('type')} message, keys {sorted(message)}, "
                              f"from shape '{shape}', has id {bool(wa_id)}, contact keys {contact_keys}")
                        continue
                    kind = message.get("type")
                    if kind == "text":
                        text = str((message.get("text") or {}).get("body", ""))
                    elif kind == "button":
                        text = str((message.get("button") or {}).get("text", ""))
                    elif kind == "interactive":
                        inner = message.get("interactive") or {}
                        picked = inner.get("button_reply") or inner.get("list_reply") or {}
                        text = str(picked.get("title", ""))
                    else:
                        text = ""
                    text = text.strip()[:MAX_CUSTOMER_TEXT]
                    print(f"whatsapp: {kind} from …{phone[-4:]}")
                    try:
                        gap = minutes_since_last(conn, phone)
                        if kind in MEDIA_KINDS:
                            if not save_message(conn, phone, "user", f"[{kind}]", wa_id):
                                continue
                            handled += 1
                            if not handed_off(conn, phone):
                                hand_off(conn, phone, f"envió {kind}")
                                send(phone, MEDIA_TEXT)
                                save_message(conn, phone, "assistant", MEDIA_TEXT)
                                notify_owner(phone, f"📎 envió {MEDIA_NAMES.get(kind, kind)} (¿comprobante de pago?)")
                            elif is_new_chat(gap, WAITING_ALERT_MINUTES):
                                notify_owner(phone, f"📎 envió {MEDIA_NAMES.get(kind, kind)} (está con un asesor)")
                            continue
                        if kind == "unsupported":
                            codes = [e.get("code") for e in message.get("errors") or []]
                            print(f"whatsapp: unsupported message, codes {codes}")
                            saved = save_message(conn, phone, "user", "[unsupported]", wa_id)
                            if saved:
                                handled += 1
                                unreadable[phone] = (saved, gap)
                            continue
                        if not text:
                            continue
                        saved = save_message(conn, phone, "user", text, wa_id)
                        if not saved:
                            continue
                        handled += 1
                        waiting[phone] = saved
                    except Exception:
                        # Already stored, so a retry from Meta is skipped; the owner sees it in the app.
                        traceback.print_exc(file=sys.stderr)
        if waiting or unreadable:
            # Give the customer a moment to finish: messages sent together get one answer.
            time.sleep(BURST_SECONDS)
        for phone, my_id in waiting.items():
            try:
                phone_lock(conn, phone, True)
                try:
                    if (newest_user_id(conn, phone) or 0) > my_id:
                        print(f"whatsapp: …{phone[-4:]} kept writing, the next delivery answers")
                        continue
                    first_id, _, text = burst(conn, phone)
                    if first_id is None:
                        continue  # already answered by another delivery
                    gap = minutes_before(conn, phone, first_id)
                    reply_to(conn, phone, text, products_loader, send, gap)
                finally:
                    phone_lock(conn, phone, False)
            except Exception:
                traceback.print_exc(file=sys.stderr)
        for phone, (my_id, gap) in unreadable.items():
            try:
                phone_lock(conn, phone, True)
                try:
                    if (newest_user_id(conn, phone) or 0) > my_id:
                        continue  # the customer wrote again, that message gets the answer
                    first_id, _, text = burst(conn, phone)
                    if first_id is None:
                        greet_unreadable(conn, phone, send, gap)
                    else:
                        # A readable text came just before it and is still unanswered: answer that one.
                        reply_to(conn, phone, text, products_loader, send, minutes_before(conn, phone, first_id))
                finally:
                    phone_lock(conn, phone, False)
            except Exception:
                traceback.print_exc(file=sys.stderr)
        prune(conn)
    finally:
        conn.close()
    return handled
