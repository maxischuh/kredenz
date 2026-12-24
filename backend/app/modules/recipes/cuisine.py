"""Which kitchen a dish comes from, in a few broad groups that people think in ("something Asian").

A person's choice wins, then the label of an agent file, then a suggestion from the source categories,
the title and typical ingredients. Without a clear sign the cuisine stays unknown.
"""
from functools import lru_cache
import re

CUISINES = ('asian', 'indian', 'middle_eastern', 'mediterranean', 'italian', 'european', 'mexican', 'american')
# What a person chooses for a dish that belongs to no particular cuisine.
NONE = 'none'

# Labels as they appear in agent files, recipe sites and Mela categories. They are also search words.
LABELS = {
    'asian': 'asiatisch asian asia chinesisch chinese japanisch japanese koreanisch korean thailändisch thai vietnamesisch vietnamese indonesisch indonesian malaysisch malaysian philippinisch filipino ostasiatisch südostasiatisch',
    'indian': 'indisch indian pakistanisch pakistani nepalesisch nepali ceylonesisch lankan',
    'middle_eastern': 'orientalisch oriental levantinisch levantine libanesisch lebanese israelisch israeli persisch persian iranisch iranian arabisch arabic syrisch syrian türkisch turkish marokkanisch moroccan nordafrikanisch',
    'mediterranean': 'mediterran mediterranean griechisch greek spanisch spanish portugiesisch portuguese kroatisch croatian',
    'italian': 'italienisch italian sizilianisch sicilian toskanisch tuscan',
    'european': 'europäisch european deutsch german österreichisch austrian schweizerisch schweizer swiss schwäbisch bayerisch bavarian französisch french britisch british englisch irisch irish skandinavisch scandinavian nordisch nordic schwedisch swedish polnisch polish russisch russian ungarisch hungarian hausmannskost',
    'mexican': 'mexikanisch mexican lateinamerikanisch peruanisch peruvian brasilianisch brazilian argentinisch tex-mex texmex',
    'american': 'amerikanisch american us-amerikanisch cajun',
}
_BY_LABEL = {label: cuisine for cuisine, labels in LABELS.items() for label in (cuisine, *labels.split())}

# Checked in this order: "Thai-Curry" is Asian, any other curry Indian.
_TITLES = tuple((cuisine, re.compile(pattern, re.I)) for cuisine, pattern in (
    ('asian', r'\bthai|vietnam|\bchina|chines|japan|korea|\basia|ramen|\budon|\bsoba\b|sushi|\bmiso|teriyaki|\bpho\b|\bpad (?:thai|kra)|gyoza|dumpling|wan ?tan|wonton|kimchi|bibimbap|bulgogi|gochujang|\bwok|s[au]tay|saté|b[aá]nh|tom (?:kha|yum)|(?:rotes|grünes|gelbes|red|green|yellow) curry|nasi goreng|mie goreng|bami|fried rice|gebratener reis|gebratene nudeln|stir[- ]?fr|sommerrolle|frühlingsrolle|summer roll|spring roll|poke\b|okonomiyaki|dan ?dan|mapo|kung pao|teppan|edamame|sesamnudel'),
    ('indian', r'indisch|indian|curry(?!wurst)|\bda+l\b|\bdhal|masala|tandoori|\bnaan|paneer|korma|vindaloo|biryani|samosa|\braita|chutney|butter chicken|chana\b|pakora'),
    ('middle_eastern', r'orient|arabisch|arabic|libanes|leban|türk|turkish|persisch|persian|marokk|morocc|hummus|falafel|shakshuka|schakschuka|tabb?oul|tahin|tajine|tagine|köfte|kofta|kebab|kebap|döner|couscous|bulgur|baba ?gh?ano|harissa|baklava|börek|labneh|za.?atar|shawarma|mujadd?ara'),
    ('italian', r'itali|pasta|spaghetti|lasagn|risotto|gnocchi|pizza|bolognese|carbonara|penne|tagliatelle|linguine|rigatoni|fusilli|orecchiette|farfalle|tortellini|ravioli|cannelloni|pesto|parmigiana|minestrone|focaccia|bruschetta|tiramis|panna cotta|polenta|saltimbocca|ossobuco|caprese|ciabatta|cacio|arrabb?iata|caponata|panzanella|cannoli|biscotti|cantuccini'),
    ('mexican', r'mexi|taco|burrito|quesadilla|enchilada|fajita|guacamole|chili (?:con|sin)|chilaquiles|tortilla(?!-? ?chips)|nachos|ceviche|empanada|churros|pico de gallo|\bmole\b'),
    ('mediterranean', r'mediterran|griech|greek|spani|portug|tza[tz]+iki|moussaka|gyros|souvlaki|paella|tapas|gazpacho|patatas bravas|feta|halloumi|ratatouille'),
    ('american', r'americ|amerik|burger|mac (?:and|&|\'?n\'?) cheese|pulled pork|bbq|barbecue|brownie|cheesecake|chocolate chip|pancakes?\b|cornbread|coleslaw|jambalaya|gumbo|hot ?dog|caesar|clam chowder|sloppy joe|cinnamon roll|donut|pumpkin pie|buffalo wings|cobb salad'),
    ('european', r'deutsch|german|currywurst|schwäb|bayer|bayrisch|österreich|schweiz|franz|french|schwed|swed|irish|ungar|spätzle|spaetzle|schnitzel|gulasch|goulash|knödel|klöß|maultasche|sauerbraten|roulade|rouladen|frikadelle|königsberger|kartoffelsalat|kartoffelpuffer|reibekuchen|rösti|raclette|fondue|kaiserschmarrn|strudel|stollen|lebkuchen|flammkuchen|zwiebelkuchen|quiche|boeuf|bœuf|coq au|crêpe|crepe|galette|croque|bouillabaisse|gratin|rotkohl|sauerkraut|grünkohl|labskaus|eintopf|köttbullar|smørrebrød|shepherd|fish and chips|scone|stew\b|borschtsch|pierogi|pelmeni|pfannkuchen|linzer|schwarzwälder|vanillekipferl|germknödel|grießbrei|milchreis|rote grütze|spargel'),
))
# One of these alone says little, so two different ones are needed.
_INGREDIENTS = tuple((cuisine, re.compile(pattern, re.I)) for cuisine, pattern in (
    ('asian', r'soja ?(?:sauce|soße)|soy sauce|fischsauce|fish sauce|austernsauce|oyster sauce|hoisin|mirin|miso|reisessig|rice vinegar|sesamöl|sesame oil|gochujang|sriracha|sambal|zitronengras|lemongrass|thai-?basilikum|thai basil|currypaste|curry paste|pak ?choi|bok choy|reisnudeln|rice noodles|nori|dashi|sichuan|szechuan|limettenbl[aä]tt|lime leaves|galgant|galangal'),
    ('indian', r'garam masala|kurkuma|turmeric|kardamom|cardamom|ghee|paneer|bockshornklee|fenugreek|curry(?:pulver|bl[aä]tter| powder| leaves)|kreuzkümmel|cumin|senfkörner|mustard seeds|rote linsen|red lentils|basmati'),
    ('middle_eastern', r'tahin|sesammus|harissa|ras el hanout|za.?atar|sumach?\b|granatapfel|pomegranate|bulgur|couscous|baharat|rosenwasser|rose ?water|salzzitrone|preserved lemon'),
    ('italian', r'parmesan|parmigiano|pecorino|mozzarella|mascarpone|ricotta|pancetta|guanciale|prosciutto|basilikum|basil\b|burrata|balsamico|balsamic|n.?duja|spaghetti|penne|lasagneplatten|risottoreis|arborio'),
    ('mexican', r'tortilla|jalapeñ?n?o|chipotle|kidneybohnen|kidney beans|schwarze bohnen|black beans|koriandergrün|cilantro|avocado|limette|\blime\b|\bmais\b|sweetcorn|queso'),
    ('mediterranean', r'feta|halloumi|kalamata|oliven\b|olives|chorizo|manchego|artischocke|artichoke|kapern|capers|aubergine|eggplant|zaziki|tzatziki|oregano'),
))


def of_label(value: str | None) -> str | None:
    """The group of a written label such as "Thailändisch", "Italian cuisine" or "asian"; unknown ones stay unknown."""
    if not value:
        return None
    label = value.casefold().strip()
    found = _BY_LABEL.get(label)
    return found or next((_BY_LABEL[word] for word in re.split(r'[\s,/&()]+', label) if word in _BY_LABEL), None)


@lru_cache(maxsize=8192)
def suggest(title: str, categories: tuple[str, ...], ingredients: str) -> str | None:
    for category in categories:
        if found := _BY_LABEL.get(category.casefold().strip()):
            return found
    for text in (title, *categories):
        for cuisine, pattern in _TITLES:
            if pattern.search(text):
                return cuisine
    signs = sorted(((len({match.casefold() for match in pattern.findall(ingredients)}), cuisine) for cuisine, pattern in _INGREDIENTS), reverse=True)
    # Equally strong signs for two kitchens are no answer.
    return signs[0][1] if signs[0][0] >= 2 and signs[0][0] > signs[1][0] else None
