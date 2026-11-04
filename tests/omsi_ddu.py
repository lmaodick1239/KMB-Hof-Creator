"""Bounded interpreter for this DDU script; this is not the OMSI engine."""
import argparse
from collections import defaultdict
import json
import math
from pathlib import Path
import re


class DDU:
    def __init__(self, script, hof):
        self.blocks = {}
        current = None
        for line in Path(script).read_text().splitlines():
            if line.startswith("'"):
                continue
            for token in re.findall(r'"[^"\n]*"|\([^)]*\)|\{[^}]*\}|\S+', line):
                if token.startswith(('{macro:', '{trigger:')):
                    current = token[1:-1]
                    self.blocks[current] = []
                elif token == '{end}':
                    current = None
                elif current:
                    self.blocks[current].append(token)
        self.f = [0.] * 8
        self.s = [''] * 8
        self.r = [0.] * 8
        self.n = defaultdict(float, elec_busbar_main=1, engine_on=1, Envir_Brightness=1)
        self.v = defaultdict(str)
        self.system = defaultdict(float, Timegap=0.05, Day=4, Month=11, Year=2026, Time=43200)
        self.hof = hof
        self.bus = []
        for item in hof.ddu:
            self.bus.append((item.RTNO, [f'{item.Outbound_dir}          {item.sectiontimes_Y}', f'{item.Inbound_dir}           {item.sectiontimes_Z}', item._Outbound_price, item._Inbound_price]))
        for item in hof.stopreporter:
            self.bus.append((item.name, [item.EngDisplay, item.Line2String, item._Outbound_sectionfare, item._Inbound_sectionfare]))
        self.routes = []
        for info in hof.infosystem:
            self.routes.extend([[info.busstop_list1_class.rtno, *info.busstop_list1_class.db_export], [info.busstop_list2_class.rtno, *info.busstop_list2_class.db_export]])
        self.run('macro:ddu_init')

    @staticmethod
    def push(stack, value):
        stack.insert(0, value)
        stack.pop()

    @staticmethod
    def pop(stack):
        value = stack.pop(0)
        stack.append('' if isinstance(value, str) else 0.)
        return value

    def run(self, name):
        tokens = self.blocks[name]
        active = []
        for token in tokens:
            enabled = all(active)
            if token == '{if}':
                active.append(bool(self.pop(self.f)) if enabled else False)
                continue
            if token == '{else}':
                active[-1] = not active[-1] if all(active[:-1]) else False
                continue
            if token == '{endif}':
                active.pop()
                continue
            if not enabled:
                continue
            if token.startswith('"'):
                self.push(self.s, token[1:-1])
            elif token.startswith('('):
                kind, name = token[1:-1].rsplit('.', 1)
                if kind == 'L.L': self.push(self.f, self.n[name])
                elif kind == 'S.L': self.n[name] = self.f[0]
                elif kind == 'L.$': self.push(self.s, self.v[name])
                elif kind == 'S.$': self.v[name] = self.s[0]
                elif kind == 'L.S': self.push(self.f, self.system[name])
                elif kind == 'C.L': self.push(self.f, 1)
                elif kind == 'T.L': pass
                elif kind == 'M.L': self.run('macro:' + name)
                elif kind == 'M.V': self.native(name)
                else: raise ValueError(token)
            elif token in ('d', '$d'):
                stack = self.s if token.startswith('$') else self.f
                self.push(stack, stack[0])
            elif re.fullmatch('[sl][0-7]', token):
                if token[0] == 's': self.r[int(token[1])] = self.f[0]
                else: self.push(self.f, self.r[int(token[1])])
            elif token in ('$SetLengthL', '$SetLengthR'):
                width = int(self.f[0]); text = self.pop(self.s)
                self.push(self.s, text[:width].ljust(width) if token.endswith('L') else text[-width:].rjust(width))
            elif token == '$length': self.push(self.f, len(self.s[0]))
            elif token == '$IntToStr': self.push(self.s, str(int(self.f[0])))
            elif token == '$IntToStrEnh': self.push(self.s, format(int(self.f[0]), self.pop(self.s)))
            elif token == '$+':
                right, left = self.pop(self.s), self.pop(self.s); self.push(self.s, left + right)
            elif token == '$=':
                right, left = self.pop(self.s), self.pop(self.s); self.push(self.f, float(left == right))
            elif token in ('trunc', 'abs', '!'):
                value = self.pop(self.f); self.push(self.f, math.trunc(value) if token == 'trunc' else abs(value) if token == 'abs' else float(not value))
            elif token in ('+', '-', '*', '/', '<', '>', '<=', '>=', '=', '&&', '||', 'min', 'max'):
                b, a = self.pop(self.f), self.pop(self.f)
                operations = {'+': lambda:a+b, '-':lambda:a-b, '*':lambda:a*b, '/':lambda:a/b, '<':lambda:a<b, '>':lambda:a>b, '<=':lambda:a<=b, '>=':lambda:a>=b, '=':lambda:a==b, '&&':lambda:bool(a) and bool(b), '||':lambda:bool(a) or bool(b), 'min':lambda:min(a,b), 'max':lambda:max(a,b)}
                self.push(self.f, float(operations[token]()))
            else: self.push(self.f, float(token))
        if active: raise ValueError('Unbalanced block ' + name)

    def native(self, name):
        if name == 'GetRouteBusstopIdent':
            index, route = int(self.f[0]), int(self.f[1])
            value = self.routes[route][index] if 0 <= route < len(self.routes) and 0 <= index < len(self.routes[route]) else ''
            self.push(self.s, value)
        elif name == 'GetBusstopIndex':
            self.push(self.f, next((i for i,(key,_) in enumerate(self.bus) if key == self.s[0]), -1))
        elif name == 'GetBusstopString':
            index, bus = int(self.f[0]), int(self.f[1])
            self.push(self.s, self.bus[bus][1][index] if 0 <= bus < len(self.bus) and 0 <= index < 4 else '')
        elif name == 'GetBusstopCount':
            route = int(self.f[0]); self.push(self.f, len(self.routes[route]) if 0 <= route < len(self.routes) else 0)
        else: raise ValueError('Unsupported native ' + name)

    def settle(self, limit=300):
        for frame in range(limit):
            self.run('macro:ddu')
            if frame > 3 and not (self.n['ddu_searchfornextstop'] or self.n['ddu_searchforpreviousstop']):
                return frame + 1
        raise RuntimeError('DDU search failed to settle')

    def snapshot(self):
        direction = 'ret' if self.n['ddu_return'] else 'out'
        return {'stop': self.v['nowddu_busstop'], 'section': self.n['ddu_nowsection'], 'total': self.n['ddu_totalsection' + direction], 'destination': self.v['ddu_routedest' + direction].strip(), 'fare': self.v['bcp_bigprice'].strip('@ '), 'pos': self.v['POS_price'].strip(), 'half': self.v['bcp_smallprice'].strip('@ '), 'stop_index': self.n['ddu_busstop']}


def report(script, hof):
    results = []
    for route in range(0, len(hof.infosystem) * 2, 2):
        for direction in (0, 1):
            vm = DDU(script, hof)
            vm.n['ddu_routeindexsel'] = route
            vm.n['ddu_selectedroute'] = route
            vm.n['ddu_return'] = direction
            vm.settle()
            snapshots = [vm.snapshot()]
            for _ in range(6):
                vm.run('trigger:ddu_but_up'); vm.settle()
                value = vm.snapshot()
                if value == snapshots[-1]: break
                snapshots.append(value)
            results.append({'pair_index': route, 'direction': direction, 'states': snapshots})
    return results


if __name__ == '__main__':
    import sys
    sys.path.insert(0, str(Path.cwd()))
    from HOF import HOF_Hanover
    parser = argparse.ArgumentParser()
    parser.add_argument('script'); parser.add_argument('hof'); args = parser.parse_args()
    h = HOF_Hanover()
    if Path(args.hof).suffix == '.db':
        h.load_from_db(args.hof)
    else:
        h.load_from_hof(args.hof)
    if not h.infosystem:
        raise ValueError('No routes loaded from HOF input')
    print(json.dumps(report(args.script, h), ensure_ascii=False, indent=2))
