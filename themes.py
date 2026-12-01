"""Colour themes the planner can pick in the sidebar. 'Light' is the built-in look and needs no extra styling."""

THEMES = {
    'Light':    dict(accent='#1b6ac9', dark=False),
    'Night':    dict(accent='#2b6cb0', dark=True, bg='#12161c', side='#191f27', field='#212934', text='#e8eaed', border='#3a4452'),
    'Red':      dict(accent='#b83227', dark=False, bg='#fdf0ef', side='#f9dcd9', field='#ffffff', text='#231a19', border='#e5bcb8'),
    'Pink':     dict(accent='#b83a70', dark=False, bg='#fdf0f6', side='#f9dbe9', field='#ffffff', text='#231a1f', border='#e6bbd0'),
    'Sea blue': dict(accent='#0a6c96', dark=False, bg='#edf6fb', side='#d3e9f5', field='#ffffff', text='#14212a', border='#b3d3e5'),
}

def css(name):
    t = THEMES[name]
    tag = t['accent']
    tags = f'''[data-testid="stMultiSelectTagsContainer"] [role="group"] > *, [data-testid="stMultiSelectTagsContainer"] > span,
[data-testid="stMultiSelectTagsContainer"] > div > span {{ background:{tag} !important; }}
[data-testid="stMultiSelectTagsContainer"] *, [data-testid="stMultiSelect"] [data-testid="stMultiSelectTagsContainer"] * {{ color:#ffffff !important; }}
[data-testid="stMultiSelectTagsContainer"] span {{ background-color:{tag} !important; }}
'''
    if name == 'Light':
        return f'<style>{tags}</style>'
    M, S = '[data-testid="stMain"]', '[data-testid="stSidebar"]'
    rules = f"""
.stApp, [data-testid="stHeader"] {{ background:{t['bg']}; color:{t['text']}; }}
{S}, {S} > div:first-child {{ background:{t['side']}; }}
.stApp h1, .stApp h2, .stApp h3, .stApp p, .stApp li, .stApp label, .stApp summary, .stApp th, .stApp td,
.stApp [data-testid="stMetricValue"], .stApp [data-testid="stWidgetLabel"], .stApp [data-testid="stMarkdownContainer"] {{ color:{t['text']}; }}
button[kind="primary"], [data-testid="stBaseButton-primary"] {{ background:{t['accent']} !important; border-color:{t['accent']} !important; }}
button[kind="primary"] p, [data-testid="stBaseButton-primary"] p {{ color:#ffffff !important; }}
button[kind="secondary"], [data-testid="stBaseButton-secondary"] {{ background:{t['field']}; border-color:{t['border']}; color:{t['text']}; }}
[data-baseweb="tag"] {{ background:{t['accent']} !important; }}
[data-baseweb="tag"] span {{ color:#ffffff !important; }}
[data-testid="stRadio"] label:has(input:checked) > div:first-child {{ background:{t['accent']} !important; }}
label:has(input[role="switch"]:checked) > div:first-child {{ background:{t['accent']} !important; }}
[data-baseweb="select"] > div, [data-baseweb="input"], [data-baseweb="base-input"], .stApp input, [data-testid="stNumberInputContainer"] button,
[data-testid="stFileUploaderDropzone"] {{ background:{t['field']} !important; color:{t['text']} !important; }}
[data-baseweb="select"] > div, [data-baseweb="input"], [data-testid="stExpander"] details,
{M} [data-testid="stVerticalBlock"], {M} th, {M} td {{ border-color:{t['border']} !important; }}
"""
    if t['dark']:
        rules += f"""
[data-baseweb="popover"] [role="listbox"], [data-baseweb="popover"] ul, [data-baseweb="popover"] li {{ background:{t['field']} !important; color:{t['text']} !important; }}
[data-baseweb="select"] svg, [data-testid="stExpander"] svg, [data-testid="stSidebar"] svg {{ fill:{t['text']}; }}
[data-testid="stFileUploader"] small, [data-testid="stFileUploader"] span, [data-testid="stFileUploader"] div {{ color:{t['text']}; }}
[data-testid="stDataFrame"] {{ filter: invert(0.9) hue-rotate(180deg); }}
[data-testid="stAlertContainer"] {{ background:#202938 !important; border-left:5px solid #4c9bf0; }}
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentError"]) {{ background:#3a2024 !important; border-left-color:#ff6b6b; }}
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentWarning"]) {{ background:#362e19 !important; border-left-color:#f2b632; }}
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentSuccess"]) {{ background:#17321f !important; border-left-color:#3ecf7a; }}
.stApp [data-testid="stAlertContainer"] * {{ color:#f1f3f5 !important; }}
[data-baseweb="select"] *, [data-baseweb="input"] *, [data-baseweb="base-input"] * {{ background-color:{t['field']} !important; color:{t['text']} !important; border-color:{t['border']} !important; }}
[data-baseweb="tag"], [data-baseweb="tag"] * {{ background-color:{t['accent']} !important; color:#ffffff !important; }}
[data-testid="stFileUploaderFile"], [data-testid="stFileUploaderFile"] *, [data-testid="stFileChip"], [data-testid="stFileChip"] * {{ background-color:{t['field']} !important; color:{t['text']} !important; }}
[data-testid="stCode"], [data-testid="stCode"] * {{ background-color:{t['field']} !important; }}
[data-testid="stExpander"] summary, [data-testid="stExpander"] summary:hover, [data-testid="stExpander"] summary:focus,
[data-testid="stExpander"] details {{ background:{t['bg']} !important; color:{t['text']} !important; }}
[data-testid="stSelectbox"] [role="group"], [data-testid="stMultiSelect"] [role="group"], [data-testid="stSelectbox"] input,
[data-testid="stMultiSelect"] input {{ background:{t['field']} !important; color:{t['text']} !important; border-color:{t['border']} !important; }}
[data-testid="stSelectbox"] [role="group"] *:not(input), [data-testid="stMultiSelect"] [role="group"] button {{ color:{t['text']} !important; }}
[role="listbox"], [role="option"], :has(> [role="listbox"]) {{ background-color:{t['field']} !important; color:{t['text']} !important; }}
[role="option"] * {{ color:{t['text']} !important; }}
[role="option"][data-focused], [role="option"]:hover {{ background-color:{t['side']} !important; }}
.stMarkdownColoredText[style*="rgb(158"] {{ color:#ff8f8f !important; }}
.stApp .stMarkdownColoredText:not([style*="rgb(158"]) {{ color:#5fdc94 !important; }}
"""
    return f'<style>{rules}{tags}</style>'
