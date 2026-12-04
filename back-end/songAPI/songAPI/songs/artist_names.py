import re
import unicodedata


ARTIST_ALIASES = {
    'Alcir Pires Vermelho': 'Alcyr Pires Vermelho',
    'Alfredo da Rocha Viana Filho': 'Pixinguinha',
    'Antonio Adolfo': 'Antônio Adolfo',
    'Antonio Almeida': 'Antônio Almeida',
    'Antonio Carlos Jobim': 'Antônio Carlos Jobim',
    'Tom Jobim': 'Antônio Carlos Jobim',
    'Antonio Cicero': 'Antônio Cícero',
    'Antonio Maria': 'Antônio Maria',
    'Antonio Risério': 'Antônio Risério',
    'Antônio Nassara': 'Antônio Nássara',
    'Claudio Cartier': 'Cláudio Cartier',
    'Cristovão Bastos': 'Cristóvão Bastos',
    'Gutemberg Guarabira': 'Gutemberg Guarabyra',
    'Haroldo Tapajos': 'Haroldo Tapajós',
    'Lourival Carvalho (Louro)': 'Louro',
    'Luiz Claudio Ramos': 'Luiz Cláudio Ramos',
    'Luiz Eca': 'Luiz Eça',
    'Lysias Enio': 'Lysias Ênio',
    'Lysis Enio': 'Lysias Ênio',
    'Moacyr Santos': 'Moacir Santos',
    'Oswaldo Santiago': 'Osvaldo Santiago',
    'Paulo Cesar Feital': 'Paulo César Feital',
    'Paulo Cesar Pinheiro': 'Paulo César Pinheiro',
    'Paulo Emilio': 'Paulo Emílio',
    'Paulo Tapajos': 'Paulo Tapajós',
    'Ronaldo Boscoli': 'Ronaldo Bôscoli',
    'Ronaldo Bóscoli': 'Ronaldo Bôscoli',
    'Silvio Cesar': 'Silvio César',
    'Vinicius Cantuária': 'Vinícius Cantuária',
    'Vinicius de Moraes': 'Vinícius de Moraes',
    'Wally Salomão': 'Waly Salomão',
    'Zé Gonçalves': 'José Gonçalves',
}

MULTISPACE_RE = re.compile(r'\s+')
NON_ALNUM_RE = re.compile(r'[^a-z0-9]+')


def normalized_artist_identity(value):
    collapsed = MULTISPACE_RE.sub(' ', value).strip()
    normalized = unicodedata.normalize('NFKD', collapsed)
    without_accents = ''.join(
        character
        for character in normalized
        if not unicodedata.combining(character)
    ).casefold()
    return ' '.join(NON_ALNUM_RE.sub(' ', without_accents).split())


ALIASES_BY_IDENTITY = {
    normalized_artist_identity(alias): canonical
    for alias, canonical in ARTIST_ALIASES.items()
}


def canonicalize_artist_name(value):
    cleaned = MULTISPACE_RE.sub(' ', value).strip()
    return ALIASES_BY_IDENTITY.get(normalized_artist_identity(cleaned), cleaned)


def canonicalize_artist_text(value):
    canonical_names = {}
    for raw_name in value.split(','):
        canonical_name = canonicalize_artist_name(raw_name)
        if canonical_name:
            canonical_names[normalized_artist_identity(canonical_name)] = canonical_name
    return ', '.join(
        canonical_names[identity]
        for identity in sorted(canonical_names)
    )
