"""Compose supported English phrases from explicit ISL glosses (sign labels)."""
import re

from .core import Composer


def is_gloss(value):
    return isinstance(value, str) and (
        value == 'I' or (len(value) > 1 and re.fullmatch(r'[A-Z]+(?:[-_][A-Z]+)*', value) is not None)
    )


PHRASES = {
    ('HELLO',): 'Hello!',
    # Explicit daily-life sequence: the two repeated detected labels in the
    # camera output are covered, while other repeated signs remain meaningful.
    ('HELLO', 'MEDICINE', 'MEDICINE', 'EAT', 'FOOD', 'EAT'): 'Hello. Take medicine, then eat food.',
    ('HELLO', 'MEDICINE', 'EAT', 'FOOD'): 'Hello. Take medicine, then eat food.',
    ('MEDICINE', 'MEDICINE', 'EAT', 'FOOD', 'EAT'): 'Take medicine, then eat food.',
    ('MEDICINE', 'EAT', 'FOOD'): 'Take medicine, then eat food.',
    ('THANK_YOU',): 'Thank you.',
    ('THANK', 'YOU'): 'Thank you.',
    ('HOW', 'YOU'): 'How are you?',
    ('YOU', 'HOW'): 'How are you?',
    # Phrase/word labels from the separate local ISL_Model_Source checkpoint.
    # These rules make the composer ready for those labels; they do not add
    # those classes to the active Phase 2 camera classifier.
    ('HOW_ARE_YOU',): 'How are you?',
    ('HOSPITAL',): 'Hospital.',
    ('MONDAY',): 'Monday.',
    ('NIGHT',): 'Night.',
    ('SHOE',): 'Shoe.',
    ('STREET',): 'Street.',
    ('YELLOW',): 'Yellow.',
    # Daily-life vocabulary is available to the explicit sentence composer.
    # These are not classes in the active eight-label camera model.
    ('FOOD',): 'Food.', ('WATER',): 'Water.', ('EAT',): 'Eat.',
    ('DRINK',): 'Drink.', ('HUNGRY',): 'Hungry.',
    ('MEDICINE',): 'Medicine.', ('SICK',): 'Sick.', ('PAIN',): 'Pain.',
    ('HELP',): 'Help.', ('YES',): 'Yes.', ('NO',): 'No.',
    ('MOTHER',): 'Mother.', ('FATHER',): 'Father.',
    ('SLEEP',): 'Sleep.', ('DOCTOR',): 'Doctor.', ('TOILET',): 'Toilet.',
    ('BATHROOM',): 'Bathroom.', ('FEVER',): 'Fever.',
    ('THIRSTY',): 'Thirsty.', ('TIRED',): 'Tired.', ('PLEASE',): 'Please.',
    ('STOP',): 'Stop.', ('WAIT',): 'Wait.', ('HOME',): 'Home.',
    ('EMERGENCY',): 'Emergency!',
    ('WHERE', 'YOU', 'GO'): 'Where are you going?',
    ('YOU', 'WHERE', 'GO'): 'Where are you going?',
    ('WHERE', 'I'): 'Where am I?',
    ('I', 'WHERE'): 'Where am I?',
    ('TOMORROW', 'MONDAY'): 'Tomorrow is Monday.',
    ('MONDAY', 'TOMORROW'): 'Tomorrow is Monday.',
    ('YELLOW', 'SHOE'): 'Yellow shoe.',
    ('SHOE', 'YELLOW'): 'Yellow shoe.',
    ('I', 'EAT'): 'I eat.',
    ('I', 'DRINK', 'WATER'): 'I drink water.',
    ('I', 'WANT', 'EAT'): 'I want to eat.',
    ('I', 'WANT', 'DRINK'): 'I want a drink.',
    ('I', 'WANT', 'FOOD'): 'I want food.',
    ('I', 'WANT', 'WATER'): 'I want water.',
    ('I', 'NEED', 'MEDICINE'): 'I need medicine.',
    ('I', 'NEED', 'WATER'): 'I need water.',
    ('I', 'NEED', 'FOOD'): 'I need food.',
    ('I', 'NEED', 'DOCTOR'): 'I need a doctor.',
    ('I', 'NEED', 'TOILET'): 'I need to use the toilet.',
    ('I', 'NEED', 'BATHROOM'): 'I need to use the bathroom.',
    ('I', 'NEED', 'SLEEP'): 'I need to sleep.',
    ('I', 'WANT', 'SLEEP'): 'I want to sleep.',
    ('I', 'FEVER'): 'I have a fever.',
    ('I', 'THIRSTY'): 'I am thirsty.',
    ('I', 'TIRED'): 'I am tired.',
    ('I', 'EMERGENCY'): 'I have an emergency.',
    ('I', 'GO', 'HOME'): 'I am going home.',
    ('YOU', 'GO', 'HOME'): 'You are going home.',
    ('WHERE', 'TOILET'): 'Where is the toilet?',
    ('WHERE', 'BATHROOM'): 'Where is the bathroom?',
    ('PLEASE', 'WAIT'): 'Please wait.',
    ('PLEASE', 'STOP'): 'Please stop.',
    ('PLEASE', 'HELP'): 'Please help me.',
    ('I', 'NEED', 'HELP'): 'I need help.',
    ('YOU', 'NEED', 'HELP'): 'Do you need help?',
    ('I', 'HUNGRY'): 'I am hungry.',
    ('I', 'SICK'): 'I am sick.',
    ('I', 'PAIN'): 'I feel pain.',
    ('PAIN', 'I'): 'I feel pain.',
    ('YOU', 'NEED', 'MEDICINE'): 'You need medicine.',
    ('MOTHER', 'NEED', 'MEDICINE'): 'Mother needs medicine.',
    ('FATHER', 'NEED', 'MEDICINE'): 'Father needs medicine.',
}
PLACES = {'COLLEGE': 'to college', 'SCHOOL': 'to school', 'HOME': 'home'}
OBJECTS = {'WATER': 'water', 'FOOD': 'food', 'HELP': 'help'}
SUBJECTS = {'I': 'I', 'WE': 'We', 'YOU': 'You'}
DAILY_LIFE_GLOSSES = (
    'FOOD', 'WATER', 'EAT', 'DRINK', 'HUNGRY', 'MEDICINE', 'SICK', 'PAIN',
    'HELP', 'YES', 'NO', 'MOTHER', 'FATHER', 'NEED', 'WANT', 'SLEEP',
    'DOCTOR', 'TOILET', 'BATHROOM', 'FEVER', 'THIRSTY', 'TIRED', 'PLEASE',
    'STOP', 'WAIT', 'HOME', 'EMERGENCY',
)


def compose_english(glosses):
    """Return a supported sentence, or None when no rule fits the full sequence."""
    tokens = tuple('I' if gloss == 'ME' else gloss for gloss in glosses)
    if tokens in PHRASES:
        return PHRASES[tokens]
    # A repeated capture from a held sign can occur at either end of a
    # sequence. Collapse adjacent duplicates only for recognized templates.
    compact = tuple(token for index, token in enumerate(tokens)
                    if index == 0 or token != tokens[index - 1])
    if compact != tokens and compact in PHRASES:
        return PHRASES[compact]
    # Small, explicit templates keep the eight live glosses composable
    # without guessing at arbitrary word order.
    if tokens == ('I', 'GO'):
        return 'I am going.'
    if tokens == ('YOU', 'GO'):
        return 'You are going.'
    if tokens == ('TOMORROW', 'GO'):
        return 'Go tomorrow.'
    if tokens == ('SCHOOL', 'GO') or tokens == ('GO', 'SCHOOL'):
        return 'Go to school.'
    if tokens in (('I', 'SCHOOL', 'GO'), ('I', 'GO', 'SCHOOL')):
        return 'I go to school.'
    if tokens in (('YOU', 'SCHOOL', 'GO'), ('YOU', 'GO', 'SCHOOL')):
        return 'You go to school.'
    if tokens == ('TOMORROW', 'SCHOOL', 'GO'):
        return 'Go to school tomorrow.'
    if tokens == ('YOU', 'TOMORROW', 'SCHOOL', 'GO'):
        return 'You will go to school tomorrow.'
    if tokens == ('I', 'GO', 'HOSPITAL'):
        return 'I am going to the hospital.'
    if tokens == ('YOU', 'GO', 'HOSPITAL'):
        return 'You are going to the hospital.'
    if not tokens or tokens[0] not in SUBJECTS:
        return None
    subject = SUBJECTS[tokens[0]]
    rest = tokens[1:]
    if len(rest) == 3 and rest[0] == 'TOMORROW' and rest[1] in PLACES and rest[2] == 'GO':
        return f'{subject} will go {PLACES[rest[1]]} tomorrow.'
    if len(rest) == 2 and rest[0] in OBJECTS and rest[1] in ('WANT', 'NEED'):
        return f'{subject} {rest[1].lower()} {OBJECTS[rest[0]]}.'
    if len(rest) == 2 and rest[0] in PLACES and rest[1] == 'GO':
        return f'{subject} go {PLACES[rest[0]]}.'
    return None


def age_group(age):
    if age is None:
        return 'Unknown'
    if age < 13:
        return 'Child'
    if age < 20:
        return 'Teenager'
    return 'Senior' if age >= 60 else 'Adult'


def adapt_sentence_for_age(sentence, age, style='age', audience_override=None):
    """Apply reviewed, meaning-preserving short forms; never invent content."""
    if sentence is None:
        return None
    group = audience_override or age_group(age)
    if group == 'Teen':  # Backward compatibility with saved UI selections.
        group = 'Teenager'
    if sentence == 'Do you need help?' and style == 'age':
        return {
            'Child': 'Do you need help?',
            'Teenager': 'Do you need any help?',
            'Adult': 'Do you need assistance?',
            'Senior': 'Would you like some help?',
        }.get(group, sentence)
    if sentence == 'I am hungry.' and style == 'age':
        return {
            'Child': "I'm hungry.",
            'Teenager': "I'm hungry.",
            'Adult': 'I feel hungry.',
            'Senior': 'I feel hungry.',
        }.get(group, sentence)
    if sentence == 'I need help.' and style == 'age':
        return {
            'Child': 'I need help.',
            'Teenager': 'I need help.',
            'Adult': 'I need assistance.',
            'Senior': 'I need assistance.',
        }.get(group, sentence)
    use_simple = style == 'simple' or (style == 'age' and group in ('Child', 'Senior'))
    if not use_simple:
        return sentence
    equivalents = {
        'Hello!': 'Hi!',
        'Hello. Take medicine, then eat food.': 'Hi. Take medicine, then eat food.',
        'Thank you.': 'Thanks.',
        'I am going.': "I'm going.",
        'You are going.': "You're going.",
        # Preserve the future meaning of complete place/time sentences while
        # shortening only the auxiliary. These include the active pilot path
        # I + TOMORROW + SCHOOL + GO.
        'I will go to school tomorrow.': "I'll go to school tomorrow.",
        'You will go to school tomorrow.': "You'll go to school tomorrow.",
        'I will go to college tomorrow.': "I'll go to college tomorrow.",
        'You will go to college tomorrow.': "You'll go to college tomorrow.",
        'I will go home tomorrow.': "I'll go home tomorrow.",
        'You will go home tomorrow.': "You'll go home tomorrow.",
        'I am hungry.': "I'm hungry.",
        'I am sick.': "I'm sick.",
        'I am going home.': "I'm going home.",
        'You are going home.': "You're going home.",
    }
    return equivalents.get(sentence, sentence)


class SentenceComposer(Composer):
    held_status = 'Held sign; release your hands to repeat it'

    def __init__(self, *settings):
        super().__init__(*settings)
        self.glosses = []
        self.finished = ''
        self.status = 'Enter sign labels to start a sentence'

    def accepts(self, label):
        return is_gloss(label)

    def commit(self, label):
        self.glosses.append(label)

    def add_manual(self, text):
        tokens = text.upper().split()
        if not tokens or not all(is_gloss(token) for token in tokens):
            raise ValueError('Enter sign labels separated by spaces, such as ME TOMORROW COLLEGE GO.')
        self.glosses.extend(tokens)

    @property
    def preview(self):
        return compose_english(self.glosses)

    def finish(self):
        if not self.glosses:
            raise ValueError('Add sign labels first.')
        sentence = self.preview
        if sentence is None:
            raise ValueError('No English rule for this sequence. The sign labels are still in the draft.')
        self.finished = sentence
        self.glosses.clear()
        return sentence
