"""Phase 2 knowledge-base corpus (separate from the Phase 1 DOCS so Phase 1 ground truth is unchanged).

Each article: (id, title, body, key_terms). key_terms are facts a real summary of
that article would contain; checkers require at least one per expected article.
"""

KB = [
    (1, "Bicycle chain lubrication", "Clean the chain before oiling it, otherwise grit turns into grinding paste. Apply one drop of lubricant per roller "
        "and wipe off the excess after five minutes. Wet lube suits rainy rides; dry lube attracts less dust.", ["drop", "roller", "wet lube", "dry lube", "grit"]),
    (2, "Bicycle tire pressure guide", "Road tires usually run at 80 to 100 psi, mountain bike tires at 25 to 35 psi. Lower pressure gives grip "
        "on loose ground but raises the risk of pinch flats. Check pressure weekly because tubes lose air slowly.", ["psi", "pinch flat", "weekly"]),
    (3, "Replacing bicycle brake pads", "Replace rim brake pads when the grooves are worn away. Align the new pad so it hits the rim squarely and "
        "does not touch the tire. Disc brake pads need replacing below 1.5 mm of material.", ["grooves", "1.5 mm", "rim", "disc"]),
    (4, "Sourdough starter basics", "A sourdough starter is flour and water colonised by wild yeast and lactic acid bacteria. Feed it equal weights "
        "of flour and water daily. It is ready when it doubles within six hours of feeding.", ["wild yeast", "lactic", "doubles", "equal weights"]),
    (5, "Shaping and proofing sourdough", "After bulk fermentation, shape the dough into a tight ball to build surface tension. Proof it in a "
        "banneton overnight in the fridge. Cold proofing improves flavour and makes scoring easier.", ["banneton", "overnight", "surface tension", "fridge"]),
    (6, "Baking sourdough in a Dutch oven", "Preheat the Dutch oven to 250 C for 45 minutes. Bake with the lid on for 20 minutes to trap "
        "steam, then remove the lid and bake 20 to 25 minutes more until the crust is deep brown.", ["250", "lid", "steam", "45 minutes"]),
    (7, "Watering houseplants correctly", "Most houseplants die from overwatering, not drought. Water when the top two centimetres of soil are "
        "dry and make sure the pot drains. Succulents need water only every two to three weeks.", ["overwatering", "two centimetres", "drains", "succulents"]),
    (8, "Light needs of houseplants", "South-facing windows give the most light in the northern hemisphere. Ferns and calatheas prefer bright "
        "indirect light, while cacti tolerate direct sun. Leggy growth is a sign of too little light.", ["south-facing", "indirect", "leggy", "ferns"]),
    (9, "Repotting houseplants", "Repot when roots circle the pot or grow out of the drainage holes. Choose a pot only 2 to 5 cm wider than the "
        "old one. Spring is the best season because plants are starting to grow.", ["roots", "2 to 5 cm", "spring", "drainage"]),
    (10, "Home composting: greens and browns", "A compost heap needs nitrogen-rich greens such as vegetable scraps and carbon-rich browns such as "
         "dry leaves and cardboard. Aim for roughly three parts browns to one part greens by volume.", ["greens", "browns", "three parts", "nitrogen"]),
    (11, "Turning and moisture in compost", "Turn the heap every one to two weeks to add oxygen. The material should feel like a wrung-out "
         "sponge. A bad smell usually means too much moisture or too many greens.", ["oxygen", "wrung-out sponge", "smell", "turn"]),
    (12, "What not to compost at home", "Keep meat, dairy and oily food out of a home compost heap because they attract pests. Diseased plants "
         "and pet waste should also be excluded. Cooked rice can carry bacteria.", ["meat", "dairy", "pests", "pet waste"]),
    (13, "Observing the night sky", "Let your eyes adapt to the dark for at least 20 minutes and use a red torch to keep night vision. "
         "Binoculars of 7x50 or 10x50 are a good first instrument.", ["20 minutes", "red", "7x50", "binoculars"]),
    (14, "Rainwater harvesting for gardens", "A 100 square metre roof collects about 60 litres from 1 mm of rain. Fit a first-flush diverter "
         "to discard the dirtiest water and cover tanks to keep out mosquitoes.", ["60 litres", "first-flush", "mosquitoes"]),
    (15, "Choosing a bicycle helmet", "Look for a certified helmet that sits level about two finger widths above the eyebrows. Replace it after "
         "any crash, even if no damage is visible.", ["certified", "two finger", "crash"]),
]
BY_ID = {d[0]: d for d in KB}


def kb_search(q: str) -> list[tuple[int, str]]:
    terms = [t for t in q.lower().split() if t]
    scored = []
    for d, t, body, _ in KB:
        hay = (t + " " + body).lower()
        s = sum(hay.count(term) for term in terms) + 3 * sum(t.lower().count(term) for term in terms)
        if s:
            scored.append((-s, d, t))
    scored.sort()
    return [(d, t) for _, d, t in scored]
