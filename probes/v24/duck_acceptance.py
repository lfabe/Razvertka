"""D07 evidence checks. Import and verify saved evidence without opening CAD or Tk."""
import math
import re
from uuid import UUID

from tests.duck_cases import nominal
from .duck_probe import ROLES, require, verify_d01


ORDER = [*ROLES, 'root']
PACKAGE_SHA256 = '4cd7f22a5f18b587344f08c96c4d1ef1805afe0238d0c5a93cad5a2dd1216284'
LEGACY = tuple(f'{group}.{i:02}' for group, n in (('cone',6), ('cylinder',5)) for i in range(1,n+1))
CASES = dict(nominal=nominal(), inner=dict(nominal(), D=196., basis='inner', B1=0., B2=89., B3=359.9),
             equal=dict(nominal(), L2=200.), short=dict(nominal(), L1=40., L3=690.))
EDITS = dict(root=('H',325.), left=('B1',55.), middle=('B2',130.), right=('B3',235.))


def _number(v):
    return type(v) in (int, float) and math.isfinite(v)


def _near(v, expected):
    return _number(v) and abs(v-expected) <= .001


def _dimensions(actual, expected, label):
    require(actual.keys() == expected.keys() and all(
        actual[k] == x if isinstance(x, str) else _near(actual[k], x)
        for k,x in expected.items()), f'Не совпали размеры {label}')


def _hash(value):
    return isinstance(value, str) and re.fullmatch('[a-f0-9]{64}', value)


def _files(data, roles=ORDER):
    require(set(data) == set(roles) and all(_hash(v) for v in data.values()), 'Контрольные суммы')


def _prior(report):
    for i in range(1,7):
        entry = report[f'D0{i}']
        require('error' not in entry and entry['version'] == report['D01']['version'], f'Ошибка D0{i}')
    verify_d01(report['D01'])
    d2 = report['D02']
    for name in ('nominal','equal'):
        row = d2[name]
        _files(row['unchanged'])
        require(row['counts'] == [4,7,4] and _near(row['max_error'], 0) and row['max_error'] >= 0
                and set(row['ids']) == set(ROLES) and len(set(row['ids'].values())) == 3, 'D02 состав')
    require(d2['equal']['swapped'] is True and d2['nominal']['flat'] == 3 and
            all(d2['nominal'][k] is True for k in ('displacement','penetration','external')), 'D02 связи')
    d3 = report['D03']
    require(d3['cancelled'] is True and d3['occupied'] is True
            and d3['interrupted']['phase'] == 'incomplete', 'D03 прерывание')
    _files(d3['interrupted']['saved'], ROLES[:2])
    instances = set()
    for name in ('first','second'):
        row = d3[name]
        require(row['order'] == ORDER and len(row['instances']) == 4 and len(row['hashes']) == 4
                and all(_hash(h) for h in row['hashes'].values()), 'D03 запись')
        instances.update(UUID(s) for s in row['instances'])
    require(len(instances) == 8, 'D03 повтор UUID')
    d4 = report['D04']
    require(d4['unsaved'] == 'UNSAVED' and d4['one']['changed'] == ['middle']
            and any('Отверстие D04' in w and '32' in w for w in d4['error32']['warnings']), 'D04 операции')
    for name,a,b in [('one',1,2), ('same',2,2), ('all',2,3), ('failure',3,3),
                     ('hole',3,4), ('error32',4,5)]:
        row = d4[name]
        code = 'RECOVERED' if name == 'failure' else 'UNCHANGED' if a == b else 'UPDATED'
        _files(row['original'])
        _files(row['final'])
        require((row['code'],row['old'],row['new']) == (code,a,b)
                and (row['original']==row['final']) == (a==b), f'D04 {name}')
    d5 = report['D05']
    for i,name in enumerate(['before', *ORDER, 'cancel','write','open','unknown','external']):
        row = d5[name]
        code = ('RECOVERED' if i < 4 else 'UPDATED' if i == 4 else
                'CANCELLED' if i == 5 else 'RECOVERY_REQUIRED')
        _files(row['hashes'])
        require(row['code'] == code and row['input_restored'] is True, f'D05 {name}')
        if i <= 4:
            require(row['saved'] == ORDER[:i] and row['revision'] == (2 if i==4 else 1)
                    and _near(row['measured_B2'], 42 if i==4 else 90)
                    and (row['hashes'] == d5['before']['hashes']) == (i<4), f'D05 ревизия {name}')
    d6 = report['D06']
    require(d5['right']['phase']=='restoring', 'D05 повторный запуск восстановления')
    for name,rejected in [('operation',['UNVERIFIED_LINK']), ('occurrence',['UNVERIFIED_ASSEMBLY']),
                          ('file',['INVALID_RECORD','UNVERIFIED_LINK','MISSING'])]:
        row = d6[name]
        _files(row['before'])
        _files(row['after'])
        _dimensions(row['actual'], nominal(), name)
        require(row['code']=='LINK_REPAIRED' and row['cancelled'] is True
                and sorted(row['rejected']) == sorted(rejected)
                and row['before'] != row['after'], f'D06 {name}')
    require(d6['operation']['rollback']=='RECOVERED', 'D06 откат')


def _kit(row, name, expected, revision, local, active, editable):
    _dimensions(row['actual'], expected, name)
    _files(row['hashes'])
    require('error' not in row and all(type(v) is int for v in (row['revision'], *row['local']))
            and row['revision'] == revision and row['local'] == local and row['active'] == active
            and set(row['editable']) == set(editable)
            and row['code'] == ('CREATED' if revision == 1 else 'UPDATED'), f'D07 {name} правка')
    require(set(row['ids']) == set(ROLES) and len(set(row['ids'].values())) == 3
            and all(row['ids'].values()), f'D07 {name} идентификаторы')
    require(len(row['errors']) == 2 and all(_near(v, 0) and v >= 0 for v in row['errors']),
            f'D07 {name} плоскости стыков')
    require(set(row['instances'])==set(ORDER) and set(row['cycles'])==set(row['contact'])==set(ROLES),
            f'D07 {name} состав')
    for role in ROLES:
        cycles = row['cycles'][role]
        require(len(cycles) == 2 and all(_near(s, expected['s']) for s in cycles)
                and _near(row['contact'][role], expected['L']), f'D07 {name} шов или развёртка {role}')


def _current(report):
    d = report['D07']
    instances = set()
    for name, expected in CASES.items():
        _kit(d[name],name,expected,1,[1,1,1],'root',expected)
        instances.update(UUID(v) for v in d[name]['instances'].values())
    require(len(instances)==len(CASES)*len(ORDER), 'D07 повтор UUID')
    values = nominal()
    for i,(role,(key,value)) in enumerate(EDITS.items()):
        values[key] = value
        row = d[role]
        _kit(row,role,values,i+2,[2+int(n<i) for n in range(3)],role,values if i==0 else [key])
        require(row['ids']==d['nominal']['ids'] and row['instances']==d['nominal']['instances']
                and 'Отверстие D04' in row['foreign'],
                f'D07 {role} потеря связи или отверстия')
    cancel, old = d['cancel'], d['old']
    _files(cancel['before'])
    require(cancel['code']=='CANCELLED' and cancel['active']=='root'
            and cancel['before']==cancel['after']==d['nominal']['hashes']
            and set(d['invalid'])=={'L3','B3','short'}
            and all(isinstance(s,str) and s.strip() for s in d['invalid'].values()),
            'D07 отмена или ошибочный ввод')
    require(old['version']=='0.11.0' and old['code']=='INVALID_RECORD' and old['package']==PACKAGE_SHA256
            and old['before']==old['after']==d['right']['hashes']['left'], 'D07 старый помощник')
    require(set(report['legacy11'])==set(LEGACY), 'Состав регрессии')
    for key,row in report['legacy11'].items():
        require('error' not in row and row['key']==row['old_key']==key and row['created']==1
                and row['edited']==row['reopened']==2 and row['solid'] is True
                and row['flat'] is (key!='cone.01') and _near(row['before'],6.) and _near(row['after'],7.)
                and _hash(row['old_hash']) and row['old_hash']==row['copy_hash'], f'Регрессия {key}')
    state = report['restored_connections']
    require(state['before']==state['after'] and state['after']['documents']==0
            and state['after']['input'] is True and _hash(state['after']['libraries']), 'Сеанс КОМПАСа')


def verify_acceptance(report: dict) -> None:
    try:
        require(type(report) is dict and 'error' not in report, 'Ошибка запуска D07')
        _prior(report)
        _current(report)
    except (KeyError, TypeError, IndexError, AttributeError, OverflowError) as exc:
        raise ValueError(f'Неполные данные приёмки. {exc}') from exc


def run_d07():
    from .duck_live import run
    return run()
