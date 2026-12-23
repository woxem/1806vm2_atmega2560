"""Clean-room ODT monitor for the LSI-11 shield: assembler + monitor source.
All addresses octal. CMP follows PDP-11 semantics: computes src - dst.
"""

ROM_START = 0o165000
ROM_END = 0o167776
ROM_WORDS = 768
RAM_WORDS = 3072
RAM_END = 0o13776
SLU_START = 0o177560
SLU_END = 0o177566
MAIN_START = 0o165200
HALT_VECTOR = 0o165170

# monitor variables in RAM
ODT_R0 = 0o7700
ODT_R1 = 0o7702
ODT_R2 = 0o7704
ODT_R3 = 0o7706
ODT_R4 = 0o7710
ODT_R5 = 0o7712
ODT_SP = 0o7714
ODT_PC = 0o7716
ODT_PSW = 0o7720
ODT_CUR_ADDR = 0o7722
ODT_IS_REG = 0o7724
ODT_LAST_CH = 0o7726
ODT_LAST_PTR = 0o7730
ODT_ENTRY_FLAG = 0o7732
ODT_SYS_SP = 0o7700          # monitor stack base (grows down)

CONST = dict(globals())
CONST.update({k: v for k, v in list(globals().items()) if k.startswith('ODT_')})

# fixed subroutine locations (word indices from ROM_START)
ADDR_PUTC = 0o167400
ADDR_GETC = 0o167420
ADDR_PRTOCT = 0o167600
ADDR_BANNER = 0o167700
ADDR_VALID_READ = 0o167522
ADDR_HALT_ENTRY = 0o165040
ADDR_HALT_SHOW = 0o165100

REGN = {'R0': 0, 'R1': 1, 'R2': 2, 'R3': 3, 'R4': 4, 'R5': 5, 'SP': 6, 'PC': 7}

DBL = {'MOV': 1, 'CMP': 2, 'BIT': 3, 'BIC': 4, 'BIS': 5, 'ADD': 6, 'SUB': 14,
       'MOVB': 9, 'CMPB': 10, 'BITB': 11, 'BICB': 12, 'BISB': 13}
SGL = {'CLR': 0x0A00, 'COM': 0x0A40, 'INC': 0x0A80, 'DEC': 0x0AC0,
       'TST': 0x0BC0, 'ROR': 0x0C00, 'ROL': 0x0C40, 'ASR': 0x0C80, 'ASL': 0x0CC0,
       'TSTB': 0x8BC0, 'CLRB': 0x8A00}
BRANCH = {'BR': 0x01, 'BNE': 0x02, 'BEQ': 0x03, 'BPL': 0x80, 'BMI': 0x81,
          'BHI': 0x82, 'BLOS': 0x83, 'BVC': 0x84, 'BVS': 0x85,
          'BHIS': 0x86, 'BLO': 0x87}
SPECIAL = {'RCPC': 0o22, 'RCPS': 0o24, 'WCPC': 0o32, 'WCPS': 0o34, 'GO': 0o12}


def value(tok, labels):
    if isinstance(tok, int):
        return tok
    if tok in labels:
        return ROM_START + 2 * labels[tok]
    if tok in CONST:
        return CONST[tok]
    return int(tok, 0)


def operand(tok, labels):
    """Return (mode_reg, [extra tokens])."""
    if isinstance(tok, int):
        raise ValueError('operand must be #imm or @#addr or register/mode')
    if tok.startswith('@#'):
        return 0o37, [tok[2:]]
    if tok.startswith('#'):
        return 0o27, [tok[1:]]
    if tok in REGN:
        return REGN[tok], []
    if tok.startswith('@(') and tok.endswith(')+'):
        r = tok[2:-2]
        return 0o30 | REGN[r], []
    if tok.startswith('(') and tok.endswith(')+'):
        r = tok[1:-2]
        return 0o20 | REGN[r], []
    if tok.startswith('(') and tok.endswith(')'):
        r = tok[1:-1]
        return 0o10 | REGN[r], []
    if tok.startswith('-(') and tok.endswith(')'):
        r = tok[2:-1]
        return 0o40 | REGN[r], []
    raise ValueError('bad operand %r' % tok)


def size_of(st):
    kind = st[0]
    if kind == 'label':
        return 0
    if kind == 'word':
        return 1
    if kind == 'bytes':
        return (len(st[1]) + 1) // 2
    m = st[0]
    ops = st[1:]
    if m in DBL:
        n = 1
        for o in ops:
            n += len(operand(o, {})[1])
        return n
    if m in SGL:
        return 1 + len(operand(ops[0], {})[1])
    if m == 'JMP':
        return 1 + len(operand(ops[0], {})[1])
    if m == 'JSR':
        return 1 + len(operand(ops[1], {})[1])
    if m == 'RTS':
        return 1
    if m in BRANCH:
        return 1
    if m in ('RTI', 'HALT', 'NOP') or m in SPECIAL:
        return 1
    raise ValueError('unknown mnemonic %r' % m)


def assemble(prog, fixed_labels=None, base=ROM_START):
    labels = dict(fixed_labels or {})
    idx = 0
    for st in prog:
        if st[0] == 'label':
            labels[st[1]] = (base - ROM_START) // 2 + idx
        idx += size_of(st)
    out = []
    addr = base
    for st in prog:
        kind = st[0]
        if kind == 'label':
            continue
        ins_addr = addr
        if kind == 'word':
            out.append(st[1])
            addr += 2
            continue
        if kind == 'bytes':
            data = st[1]
            if len(data) % 2:
                data = data + b'\x00'
            for i in range(0, len(data), 2):
                out.append(data[i] | (data[i + 1] << 8))
                addr += 2
            continue
        m = st[0]
        ops = st[1:]
        if m in DBL:
            smr, sx = operand(ops[0], labels)
            dmr, dx = operand(ops[1], labels)
            out.append((DBL[m] << 12) | (smr << 6) | dmr)
            addr += 2
            for t in sx + dx:
                out.append(value(t, labels))
                addr += 2
        elif m in SGL:
            mr, x = operand(ops[0], labels)
            out.append(SGL[m] | mr)
            addr += 2
            for t in x:
                out.append(value(t, labels))
                addr += 2
        elif m == 'JMP':
            mr, x = operand(ops[0], labels)
            out.append(0x40 | mr)
            addr += 2
            for t in x:
                out.append(value(t, labels))
                addr += 2
        elif m == 'JSR':
            reg = REGN[ops[0]]
            mr, x = operand(ops[1], labels)
            out.append(0x0800 | (reg << 6) | mr)
            addr += 2
            for t in x:
                out.append(value(t, labels))
                addr += 2
        elif m == 'RTS':
            out.append(0x80 | REGN[ops[0]])
            addr += 2
        elif m in SPECIAL:
            out.append(SPECIAL[m])
            addr += 2
        elif m == 'RTI':
            out.append(2)
            addr += 2
        elif m == 'HALT':
            out.append(0)
            addr += 2
        elif m == 'NOP':
            out.append(0xA0)
            addr += 2
        elif m in BRANCH:
            if isinstance(ops[0], int):
                off = ops[0]
            else:
                target = value(ops[0], labels)
                off = (target - (ins_addr + 2)) // 2
            assert -128 <= off <= 127, 'branch out of range at %06o' % ins_addr
            out.append((BRANCH[m] << 8) | (off & 0xFF))
            addr += 2
        else:
            raise ValueError(m)
    return out, labels


INVERT = {'BEQ': 'BNE', 'BNE': 'BEQ', 'BLO': 'BHIS', 'BHIS': 'BLO',
          'BHI': 'BLOS', 'BLOS': 'BHI', 'BPL': 'BMI', 'BMI': 'BPL',
          'BVC': 'BVS', 'BVS': 'BVC', 'BGE': 'BLT', 'BLT': 'BGE',
          'BGT': 'BLE', 'BLE': 'BGT'}


def fix_branches(prog, base):
    """Replace out-of-range branches with inverted-branch + JMP @#label."""
    while True:
        labels = {}
        idx = 0
        for st in prog:
            if st[0] == 'label':
                labels[st[1]] = (base - ROM_START) // 2 + idx
            idx += size_of(st)
        new = []
        changed = False
        cur = 0
        for st in prog:
            if st[0] == 'label':
                new.append(st)
                continue
            if st[0] in BRANCH and not isinstance(st[1], int):
                ins_addr = base + 2 * cur
                target = value(st[1], labels)
                off = (target - (ins_addr + 2)) // 2
                if not (-128 <= off <= 127):
                    if st[0] == 'BR':
                        new.append(('JMP', '@#' + st[1]))
                        cur += 2
                    else:
                        new.append((INVERT[st[0]], 2))
                        new.append(('JMP', '@#' + st[1]))
                        cur += 3
                    changed = True
                    continue
            new.append(st)
            cur += size_of(st)
        prog = new
        if not changed:
            return prog


def L(name):
    return ('label', name)


def I(m, *ops):
    return (m,) + ops


CR, LF, BS, DEL = 13, 10, 8, 127
ZERO, SEVEN = 0o60, 0o67   # '0', '7'
SLASH, R_UP, R_LO = 0o57, 0o122, 0o162
D_UP, D_LO = 0o115, 0o155  # 'M','m'
G_UP, G_LO = 0o107, 0o147  # 'G','g'
S_UP, S_LO = 0o123, 0o163  # 'S','s'
DOLLAR = 0o44
PLUS, CARET, AT = 0o53, 0o136, 0o100
SPACE, QUESTION = 0o40, 0o77


def validate_read_prog():
    return [L('valid_read'),
            I('CMP', 'R4', '#RAM_END'),
            I('BLOS', 'valid_ok'),
            I('CMP', 'R4', '#ROM_START'),
            I('BLO', 'valid_invalid'),
            I('CMP', 'R4', '#ROM_END'),
            I('BLOS', 'valid_ok'),
            I('CMP', 'R4', '#SLU_START'),
            I('BLO', 'valid_invalid'),
            I('CMP', 'R4', '#SLU_END'),
            I('BLOS', 'valid_ok'),
            L('valid_invalid'),
            I('JMP', '@#err'),
            L('valid_ok'),
            I('RTS', 'PC')]


def monitor_prog():
    p = []
    # ---------------- entry ----------------
    p += [L('entry')]
    for r, v in [('R0', 'ODT_R0'), ('R1', 'ODT_R1'), ('R2', 'ODT_R2'),
                 ('R3', 'ODT_R3'), ('R4', 'ODT_R4'), ('R5', 'ODT_R5')]:
        p += [I('MOV', r, '@#' + v)]
    p += [
        I('RCPC'),
        I('MOV', 'R0', '@#ODT_PC'),
        I('RCPS'),
        I('MOV', 'R0', '@#ODT_PSW'),
        I('MOV', 'SP', 'R0'),
        I('BIT', '#1', 'R0'),
        I('BNE', 'use_default'),
        I('CMP', 'R0', '#4'),
        I('BLO', 'use_default'),
        I('CMP', 'R0', '#0o7674'),
        I('BHI', 'use_default'),
        I('MOV', 'SP', '@#ODT_SP'),
        I('BR', 'have_ctx'),
        L('use_default'),
        I('MOV', '#0o776', '@#ODT_SP'),
        I('TST', '@#ODT_ENTRY_FLAG'),
        I('BNE', 'have_ctx'),
        I('MOV', '#0o1000', '@#ODT_PC'),
        I('MOV', '#0o200', '@#ODT_PSW'),
        L('have_ctx'),
        I('MOV', '#ODT_SYS_SP', 'SP'),
        I('MOV', '#0o1000', '@#ODT_CUR_ADDR'),
        I('MOV', '@#ODT_CUR_ADDR', 'R4'),
        I('MOV', '(R4)', 'R2'),
        I('MOV', 'R2', '@#ODT_LAST_PTR'),
        I('CLR', '@#ODT_IS_REG'),
        I('CLR', '@#ODT_LAST_CH'),
        I('TST', '@#ODT_ENTRY_FLAG'),
        I('BEQ', 'banner_start'),
        I('JMP', '@#halt_show'),
        L('banner_start'),
        I('MOV', '#banner', 'R1'),
        L('banner_loop'),
        I('MOVB', '(R1)+', 'R0'),
        I('BEQ', 'banner_done'),
        I('JSR', 'PC', '@#putc'),
        I('BR', 'banner_loop'),
        L('banner_done'),
        # ---------------- prompt ----------------
        L('prompt'),
        I('MOV', '#ODT_SYS_SP', 'SP'),
        I('MOV', '#13', 'R0'),
        I('JSR', 'PC', '@#putc'),
        I('MOV', '#0o12', 'R0'),
        I('JSR', 'PC', '@#putc'),
        I('MOV', '#0o100', 'R0'),
        I('JSR', 'PC', '@#putc'),
        I('CLR', 'R2'),
        I('CLR', 'R3'),
        L('in1'),
        I('JSR', 'PC', '@#getc'),
        I('CMP', 'R0', '#13'),
        I('BEQ', 'prompt'),
        I('CMP', 'R0', '#0o12'),
        I('BEQ', 'prompt'),
        I('CMP', 'R0', '#8'),
        I('BEQ', 'bs1'),
        I('CMP', 'R0', '#127'),
        I('BEQ', 'bs1'),
        I('CMP', 'R0', '#0o60'),
        I('BLO', 'cmd_tbl'),
        I('CMP', 'R0', '#0o67'),
        I('BHI', 'cmd_tbl'),
        I('ASL', 'R2'), I('ASL', 'R2'), I('ASL', 'R2'),
        I('SUB', '#0o60', 'R0'),
        I('BIS', 'R0', 'R2'),
        I('MOV', '#1', 'R3'),
        I('JMP', '@#in1'),
        L('bs1'),
        I('TST', 'R3'),
        I('BEQ', 'in1'),
        I('ASR', 'R2'), I('ASR', 'R2'), I('ASR', 'R2'),
        I('BIC', '#0o160000', 'R2'),       # logical >>3 (no LSR on PDP-11)
        I('JMP', '@#in1'),
        # ---------------- command table ----------------
        L('cmd_tbl'),
        I('CMP', 'R0', '#0o57'), I('BEQ', 'open'),
        I('CMP', 'R0', '#0o122'), I('BEQ', 'reg'),
        I('CMP', 'R0', '#0o162'), I('BEQ', 'reg'),
        I('CMP', 'R0', '#0o44'), I('BEQ', 'psw'),
        I('CMP', 'R0', '#0o123'), I('BEQ', 'psw'),
        I('CMP', 'R0', '#0o163'), I('BEQ', 'psw'),
        I('CMP', 'R0', '#0o115'), I('BEQ', 'maint'),
        I('CMP', 'R0', '#0o155'), I('BEQ', 'maint'),
        I('CMP', 'R0', '#0o107'), I('BEQ', 'go'),
        I('CMP', 'R0', '#0o147'), I('BEQ', 'go'),
        I('MOV', '#0o77', 'R0'),
        I('JSR', 'PC', '@#putc'),
        I('JMP', '@#prompt'),
        # ---------------- register command ----------------
        L('reg'),
        I('TST', 'R3'),
        I('BNE', 'have_reg'),
        I('JSR', 'PC', '@#getc'),
        I('CMP', 'R0', '#0o60'),
        I('BLO', 'err'),
        I('CMP', 'R0', '#0o67'),
        I('BHI', 'err'),
        I('MOV', 'R0', 'R2'),
        I('BIC', '#0o177770', 'R2'),
        L('have_reg'),
        I('CMP', 'R2', '#7'),
        I('BHI', 'err'),
        I('ASL', 'R2'),
        I('ADD', '#ODT_R0', 'R2'),
        I('MOV', 'R2', '@#ODT_CUR_ADDR'),
        I('MOV', '#1', '@#ODT_IS_REG'),
        I('MOV', '#2', 'R3'),              # R3=2: register/PSW selected
        I('JSR', 'PC', '@#getc'),
        I('CMP', 'R0', '#0o57'),
        I('BEQ', 'open'),
        L('err'),
        I('MOV', '#0o77', 'R0'),
        I('JSR', 'PC', '@#putc'),
        I('JMP', '@#prompt'),
        # ---------------- PSW command ----------------
        L('psw'),
        I('MOV', '#ODT_PSW', 'R2'),
        I('MOV', 'R2', '@#ODT_CUR_ADDR'),
        I('MOV', '#1', '@#ODT_IS_REG'),
        I('MOV', '#2', 'R3'),
        L('psw_wait'),
        I('JSR', 'PC', '@#getc'),
        I('CMP', 'R0', '#0o57'),
        I('BEQ', 'open'),
        I('CMP', 'R0', '#0o123'),
        I('BEQ', 'psw_wait'),
        I('CMP', 'R0', '#0o163'),
        I('BEQ', 'psw_wait'),
        I('JMP', '@#err'),
        # ---------------- maintenance: print number ----------------
        L('maint'),
        I('MOV', '#13', 'R0'),
        I('JSR', 'PC', '@#putc'),
        I('MOV', '#0o12', 'R0'),
        I('JSR', 'PC', '@#putc'),
        I('JSR', 'PC', '@#prtoct'),
        I('JMP', '@#prompt'),
        # ---------------- go ----------------
        L('go'),
        I('CMP', 'R3', '#1'),
        I('BNE', 'go_exec'),
        I('BIC', '#1', 'R2'),
        I('MOV', 'R2', '@#ODT_PC'),
        L('go_exec'),
        I('MOV', '#13', 'R0'),
        I('JSR', 'PC', '@#putc'),
        I('MOV', '#0o12', 'R0'),
        I('JSR', 'PC', '@#putc'),
        I('MOV', '@#ODT_SP', 'SP'),
        I('BIT', '#1', 'SP'),
        I('BEQ', 'sp_even'),
        I('MOV', '#0o776', 'SP'),
        I('BR', 'sp_done'),
        L('sp_even'),
        I('CMP', 'SP', '#4'),
        I('BLO', 'sp_default'),
        I('CMP', 'SP', '#0o7674'),
        I('BHI', 'sp_default'),
        I('BR', 'sp_done'),
        L('sp_default'),
        I('MOV', '#0o776', 'SP'),
        L('sp_done'),
        I('MOV', '@#ODT_PC', 'R0'),
        I('WCPC'),
        I('MOV', '@#ODT_PSW', 'R0'),
        I('BIC', '#0o400', 'R0'),
        I('WCPS'),
        I('MOV', '@#ODT_R0', 'R0'),
        I('MOV', '@#ODT_R1', 'R1'),
        I('MOV', '@#ODT_R2', 'R2'),
        I('MOV', '@#ODT_R3', 'R3'),
        I('MOV', '@#ODT_R4', 'R4'),
        I('MOV', '@#ODT_R5', 'R5'),
        I('GO'),
        # ---------------- open cell / register ----------------
        L('open'),
        I('CMP', 'R3', '#2'),
        I('BEQ', 'have_addr'),
        I('TST', 'R3'),
        I('BEQ', 'have_addr'),
        I('BIC', '#1', 'R2'),
        I('MOV', 'R2', '@#ODT_CUR_ADDR'),
        I('CLR', '@#ODT_IS_REG'),
        L('have_addr'),
        L('show'),
        I('MOV', '@#ODT_CUR_ADDR', 'R4'),
        I('JSR', 'PC', '@#valid_read'),
        I('MOV', '(R4)', 'R2'),
        I('TST', '@#ODT_IS_REG'),
        I('BEQ', 'show_save_last'),
        I('CMP', 'R4', '#ODT_PSW'),
        I('BEQ', 'show_print'),
        L('show_save_last'),
        I('MOV', 'R2', '@#ODT_LAST_PTR'),
        L('show_print'),
        I('JSR', 'PC', '@#prtoct'),
        I('MOV', '#0o40', 'R0'),
        I('JSR', 'PC', '@#putc'),
        I('CLR', 'R2'),
        I('CLR', 'R3'),
        L('in2'),
        I('JSR', 'PC', '@#getc'),
        I('CMP', 'R0', '#0o57'), I('BNE', 'not_slash2'),
        I('TST', 'R3'), I('BEQ', 'show'),
        I('JMP', '@#open'),
        L('not_slash2'),
        I('CMP', 'R0', '#8'), I('BEQ', 'bs2'),
        I('CMP', 'R0', '#127'), I('BEQ', 'bs2'),
        I('CMP', 'R0', '#13'), I('BEQ', 'endcell'),
        I('CMP', 'R0', '#0o12'), I('BEQ', 'endcell'),
        I('CMP', 'R0', '#0o53'), I('BEQ', 'endcell'),
        I('CMP', 'R0', '#0o136'), I('BEQ', 'endcell'),
        I('CMP', 'R0', '#0o100'), I('BEQ', 'endcell'),
        I('CMP', 'R0', '#0o115'), I('BEQ', 'endcell'),
        I('CMP', 'R0', '#0o155'), I('BEQ', 'endcell'),
        I('CMP', 'R0', '#0o107'), I('BEQ', 'ego'),
        I('CMP', 'R0', '#0o147'), I('BEQ', 'ego'),
        I('CMP', 'R0', '#0o60'), I('BLO', 'ign'),
        I('CMP', 'R0', '#0o67'), I('BHI', 'ign'),
        I('ASL', 'R2'), I('ASL', 'R2'), I('ASL', 'R2'),
        I('SUB', '#0o60', 'R0'),
        I('BIS', 'R0', 'R2'),
        I('MOV', '#1', 'R3'),
        I('JMP', '@#in2'),
        L('ign'),
        I('MOV', '#0o77', 'R0'),
        I('JSR', 'PC', '@#putc'),
        I('JMP', '@#prompt'),
        L('bs2'),
        I('ASR', 'R2'), I('ASR', 'R2'), I('ASR', 'R2'),
        I('BIC', '#0o160000', 'R2'),
        I('JMP', '@#in2'),
        # ---------------- save cell ----------------
        L('save'),
        I('TST', 'R3'),
        I('BEQ', 'save_done'),
        I('MOV', '@#ODT_CUR_ADDR', 'R4'),
        I('JSR', 'PC', '@#valid_read'),
        I('CMP', 'R4', '#ROM_START'),
        I('BLO', 'save_write'),
        I('CMP', 'R4', '#ROM_END'),
        I('BLOS', 'err'),
        L('save_write'),
        I('MOV', 'R2', '(R4)+'),
        I('MOV', '@#ODT_CUR_ADDR', 'R4'),
        I('TST', '@#ODT_IS_REG'),
        I('BEQ', 'save_last'),
        I('CMP', 'R4', '#ODT_PSW'),
        I('BEQ', 'save_done'),
        L('save_last'),
        I('MOV', 'R2', '@#ODT_LAST_PTR'),
        L('save_done'),
        I('RTS', 'PC'),
        # ---------------- G inside cell ----------------
        L('ego'),
        I('JSR', 'PC', '@#save'),
        I('TST', '@#ODT_IS_REG'),
        I('BNE', 'go_exec'),
        I('MOV', '@#ODT_CUR_ADDR', '@#ODT_PC'),
        I('JMP', '@#go_exec'),
        # ---------------- close cell ----------------
        L('endcell'),
        I('JSR', 'PC', '@#save'),
        I('CMP', 'R0', '#13'), I('BEQ', 'prompt'),
        I('CMP', 'R0', '#0o115'), I('BEQ', 'maint'),
        I('CMP', 'R0', '#0o155'), I('BEQ', 'maint'),
        I('CMP', 'R0', '#0o12'), I('BEQ', 'next_cell'),
        I('CMP', 'R0', '#0o53'), I('BEQ', 'next_cell'),
        I('CMP', 'R0', '#0o100'), I('BEQ', 'indirect'),
        I('JMP', '@#prev_cell'),
        L('next_cell'),
        I('TST', '@#ODT_IS_REG'),
        I('BEQ', 'next_mem'),
        I('MOV', '@#ODT_CUR_ADDR', 'R4'),
        I('CMP', 'R4', '#ODT_PSW'),
        I('BEQ', 'prompt'),
        I('CMP', 'R4', '#ODT_PC'),
        I('BNE', 'next_reg'),
        I('MOV', '#ODT_R0', '@#ODT_CUR_ADDR'),
        I('JMP', '@#pnext'),
        L('next_reg'),
        I('ADD', '#2', '@#ODT_CUR_ADDR'),
        I('JMP', '@#pnext'),
        L('next_mem'),
        I('ADD', '#2', '@#ODT_CUR_ADDR'),
        I('JMP', '@#pnext'),
        L('prev_cell'),
        I('TST', '@#ODT_IS_REG'),
        I('BEQ', 'prev_mem'),
        I('MOV', '@#ODT_CUR_ADDR', 'R4'),
        I('CMP', 'R4', '#ODT_PSW'),
        I('BEQ', 'prompt'),
        I('CMP', 'R4', '#ODT_R0'),
        I('BNE', 'prev_reg'),
        I('MOV', '#ODT_PC', '@#ODT_CUR_ADDR'),
        I('JMP', '@#pnext'),
        L('prev_reg'),
        I('SUB', '#2', '@#ODT_CUR_ADDR'),
        I('JMP', '@#pnext'),
        L('prev_mem'),
        I('SUB', '#2', '@#ODT_CUR_ADDR'),
        I('JMP', '@#pnext'),
        L('indirect'),
        I('MOV', '@#ODT_CUR_ADDR', 'R4'),
        I('TST', '@#ODT_IS_REG'),
        I('BEQ', 'indirect_normal'),
        I('CMP', 'R4', '#ODT_PSW'),
        I('BNE', 'indirect_normal'),
        I('MOV', '@#ODT_LAST_PTR', 'R4'),
        I('BR', 'indirect_have_ptr'),
        L('indirect_normal'),
        I('JSR', 'PC', '@#valid_read'),
        I('MOV', '(R4)', 'R4'),
        L('indirect_have_ptr'),
        I('BIC', '#1', 'R4'),
        I('MOV', 'R4', '@#ODT_CUR_ADDR'),
        I('CLR', '@#ODT_IS_REG'),
        # ---------------- print new address ----------------
        L('pnext'),
        I('MOV', '#13', 'R0'),
        I('JSR', 'PC', '@#putc'),
        I('MOV', '#0o12', 'R0'),
        I('JSR', 'PC', '@#putc'),
        I('TST', '@#ODT_IS_REG'),
        I('BEQ', 'print_addr'),
        I('MOV', '@#ODT_CUR_ADDR', 'R0'),
        I('CMP', 'R0', '#ODT_PSW'),
        I('BEQ', 'print_psw'),
        I('MOV', '#0o122', 'R0'),           # 'R'
        I('JSR', 'PC', '@#putc'),
        I('MOV', '@#ODT_CUR_ADDR', 'R0'),
        I('SUB', '#ODT_R0', 'R0'),
        I('ASR', 'R0'),
        I('ADD', '#0o60', 'R0'),
        I('JSR', 'PC', '@#putc'),
        I('BR', 'print_slash'),
        L('print_psw'),
        I('MOV', '#0o44', 'R0'),            # '$'
        I('JSR', 'PC', '@#putc'),
        I('BR', 'print_slash'),
        L('print_addr'),
        I('MOV', '@#ODT_CUR_ADDR', 'R2'),
        I('JSR', 'PC', '@#prtoct'),
        L('print_slash'),
        I('MOV', '#0o57', 'R0'),            # '/'
        I('JSR', 'PC', '@#putc'),
        I('JMP', '@#show'),
    ]
    return p


def subroutines():
    p = []
    p += [L('putc'),
          I('TSTB', '@#0o177564'),
          I('BPL', 'putc'),
          I('MOVB', 'R0', '@#0o177566'),
          I('RTS', 'PC')]
    p += [L('getc'),
          L('getc_wait'),
          I('TSTB', '@#0o177560'),
          I('BPL', 'getc_wait'),
          I('MOV', '@#0o177562', 'R0'),
          I('BIC', '#0o177600', 'R0'),
          I('CMP', 'R0', '#0o12'),
          I('BNE', 'getc_chk'),
          I('CMP', '@#ODT_LAST_CH', '#13'),
          I('BNE', 'getc_chk'),
          I('MOV', '#0o12', '@#ODT_LAST_CH'),
          I('JMP', '@#getc_wait'),
          L('getc_chk'),
          I('MOV', 'R0', '@#ODT_LAST_CH'),
          I('CMP', 'R0', '#13'), I('BEQ', 'getc_ret'),
          I('CMP', 'R0', '#0o12'), I('BEQ', 'getc_ret'),
          I('CMP', 'R0', '#0o53'), I('BEQ', 'getc_ret'),
          I('JSR', 'PC', '@#putc'),
          L('getc_ret'),
          I('RTS', 'PC')]
    p += [L('prtoct'),
          I('MOV', '#5', 'R5'),
          I('CLR', 'R0'),
          I('ASL', 'R2'), I('ROL', 'R0'),       # first digit = bit 15 only
          I('ADD', '#0o60', 'R0'),
          I('JSR', 'PC', '@#putc'),
          L('poct'),
          I('CLR', 'R0'),
          I('ASL', 'R2'), I('ROL', 'R0'),
          I('ASL', 'R2'), I('ROL', 'R0'),
          I('ASL', 'R2'), I('ROL', 'R0'),
          I('ADD', '#0o60', 'R0'),
          I('JSR', 'PC', '@#putc'),
          I('DEC', 'R5'),
          I('BNE', 'poct'),
          I('RTS', 'PC')]
    return p


def halt_stub_prog():
    return [L('halt_entry'),
            I('MOV', '#1', '@#ODT_ENTRY_FLAG'),
            I('JMP', '@#entry')]


def halt_handler_prog():
    return [L('halt_show'),
            I('CLR', '@#ODT_ENTRY_FLAG'),
            I('MOV', '#13', 'R0'), I('JSR', 'PC', '@#putc'),
            I('MOV', '#0o12', 'R0'), I('JSR', 'PC', '@#putc'),
            I('MOV', '@#ODT_PC', 'R2'), I('JSR', 'PC', '@#prtoct'),
            I('JMP', '@#prompt')]


def build():
    fixed = {
        'putc': (ADDR_PUTC - ROM_START) // 2,
        'getc': (ADDR_GETC - ROM_START) // 2,
        'getc_wait': (ADDR_GETC - ROM_START) // 2,
        'prtoct': (ADDR_PRTOCT - ROM_START) // 2,
        'banner': (ADDR_BANNER - ROM_START) // 2,
        'valid_read': (ADDR_VALID_READ - ROM_START) // 2,
        'halt_entry': (ADDR_HALT_ENTRY - ROM_START) // 2,
        'halt_show': (ADDR_HALT_SHOW - ROM_START) // 2,
    }
    main = fix_branches(monitor_prog(), MAIN_START)
    words, labels = assemble(main, fixed, base=MAIN_START)
    rom = [0] * ROM_WORDS
    layout = []

    def put(dst, index, values):
        assert index >= 0 and index + len(values) <= len(dst), 'ROM section outside image'
        layout.append((index, index + len(values)))
        dst[index:index + len(values)] = values

    base = (MAIN_START - ROM_START) // 2
    put(rom, 0, [MAIN_START, 0o600, MAIN_START, 0o600, MAIN_START, 0o600])
    halt = (HALT_VECTOR - ROM_START) // 2
    put(rom, halt, [ADDR_HALT_ENTRY, 0o600])
    put(rom, base, words)
    handler_fixed = dict(fixed)
    handler_fixed['prompt'] = labels['prompt']
    handler_fixed['entry'] = labels['entry']
    halt_stub = halt_stub_prog()
    stub_words, _ = assemble(fix_branches(halt_stub, ADDR_HALT_ENTRY),
                             handler_fixed, base=ADDR_HALT_ENTRY)
    put(rom, (ADDR_HALT_ENTRY - ROM_START) // 2, stub_words)
    halt_handler = halt_handler_prog()
    handler_words, _ = assemble(fix_branches(halt_handler, ADDR_HALT_SHOW),
                                handler_fixed, base=ADDR_HALT_SHOW)
    put(rom, (ADDR_HALT_SHOW - ROM_START) // 2, handler_words)
    sub = subroutines()
    rom_sub = [0] * ROM_WORDS
    for name, addr in [('putc', ADDR_PUTC), ('getc', ADDR_GETC), ('prtoct', ADDR_PRTOCT)]:
        start = next(i for i, st in enumerate(sub) if st[0] == 'label' and st[1] == name)
        ends = [i for i, st in enumerate(sub) if st[0] == 'label' and st[1] in ('getc', 'prtoct') and i > start]
        end = min(ends) if ends else len(sub)
        part = fix_branches(sub[start:end], addr)
        w, lb = assemble(part, fixed, base=addr)
        put(rom_sub, (addr - ROM_START) // 2, w)
    valid_fixed = dict(fixed)
    valid_fixed['err'] = labels['err']
    valid_words, _ = assemble(fix_branches(validate_read_prog(), ADDR_VALID_READ),
                              valid_fixed, base=ADDR_VALID_READ)
    put(rom_sub, (ADDR_VALID_READ - ROM_START) // 2, valid_words)
    data = b'H1806VM2 ODT\r\n'
    words_b, _ = assemble([('bytes', data), ('word', 0)], fixed)
    put(rom_sub, (ADDR_BANNER - ROM_START) // 2, words_b)
    ordered = sorted(layout)
    for previous, current in zip(ordered, ordered[1:]):
        assert previous[1] <= current[0], 'ROM section overlap: %r and %r' % (previous, current)
    for i, w in enumerate(rom_sub):
        if w:
            rom[i] = w
    return rom, labels


def init_memory():
    ram = [0] * RAM_WORDS
    def setw(addr, val):
        ram[addr >> 1] = val
    setw(0o0, MAIN_START); setw(0o2, 0o600)
    setw(0o4, MAIN_START); setw(0o6, 0o600)
    setw(0o10, MAIN_START); setw(0o12, 0o600)
    setw(0o170, ADDR_HALT_ENTRY); setw(0o172, 0o600)
    # test program at 001000: print '!' and HALT
    setw(0o1000, 0o105737); setw(0o1002, 0o177564)
    setw(0o1004, 0o100375)
    setw(0o1006, 0o112737); setw(0o1010, 0o41)
    setw(0o1012, 0o177566)
    setw(0o1014, 0)
    return ram


if __name__ == '__main__':
    rom, labels = build()
    used = max(i for i, w in enumerate(rom) if w)
    print('ROM words used: %d (last at %06o)' % (used + 1, ROM_START + 2 * used))
    print('main code words:', len(monitor_prog()) and None)
    from pdp11 import Machine
    m = Machine()
    m.load_image(0, init_memory())
    m.load_image(ROM_START, rom)
    m.R[6] = 0
    m.R[7] = MAIN_START
    m.PSW = 0o600
    m.run(200000)
    print('OUTPUT:', bytes(m.tx_buffer), 'halted', m.halted)
