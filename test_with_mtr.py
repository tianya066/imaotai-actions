import json, re, sys
sys.path.insert(0, '.')
from imaotai.models import Account
from imaotai.client import MoutaiClient
ken = open(r'D:\My_toolbox\imaotai\repos\ken\98_check_reservation_result.py', encoding='utf-8').read()
mt_r = re.search(r"'MT-R':\s*'([^']+)'", ken).group(1)
mt_sn = re.search(r"'MT-SN':\s*'([^']+)'", ken).group(1)
raw = json.load(open('.cache/account.json', encoding='utf-8'))['accounts'][0]
raw['mt_r'] = mt_r
raw['mt_sn'] = mt_sn
acc = Account.from_dict(raw)
c = MoutaiClient(acc)
print('mt_r len', len(acc.mt_r), 'mt_sn len', len(acc.mt_sn))
try:
    res = c.query_results()
    print('query ok, count', len(res))
except Exception as e:
    print('query fail:', type(e).__name__, str(e)[:300])
