"""PDP-11 disassembler for inspecting the ODT ROM."""
from pdp11 import Machine

R = ['R0', 'R1', 'R2', 'R3', 'R4', 'R5', 'SP', 'PC']

DBL = {1: 'MOV', 2: 'CMP', 3: 'BIT', 4: 'BIC', 5: 'BIS', 6: 'ADD',
       9: 'MOVB', 10: 'CMPB', 11: 'BITB', 12: 'BICB', 13: 'BISB', 14: 'SUB'}
SGL = {0x0A00: 'CLR', 0x0A40: 'COM', 0x0A80: 'INC', 0x0AC0: 'DEC',
       0x0B00: 'NEG', 0x0B40: 'ADC', 0x0B80: 'SBC', 0x0BC0: 'TST',
       0x0C00: 'ROR', 0x0C40: 'ROL', 0x0C80: 'ASR', 0x0CC0: 'ASL'}
BR = {0x01: 'BR', 0x02: 'BNE', 0x03: 'BEQ', 0x04: 'BGE', 0x05: 'BLT',
      0x06: 'BGT', 0x07: 'BLE', 0x80: 'BPL', 0x81: 'BMI', 0x82: 'BHI',
      0x83: 'BLOS', 0x84: 'BVC', 0x85: 'BVS', 0x86: 'BHIS', 0x87: 'BLO'}


def operand(m, mr, pc, byte=False):
    """Return (text, next_pc). pc = address after the instruction word."""
    mode, reg = (mr >> 3) & 7, mr & 7
    if mode == 0:
        return R[reg], pc
    if mode == 1:
        return '(@%s)' % R[reg], pc
    if mode == 2:
        if reg == 7:
            val = m.read_word(pc)
            return ('#%06o' % val) if not byte else ('#%02o' % (val & 0xFF)), pc + 2
        return '(%s)+' % R[reg], pc
    if mode == 3:
        if reg == 7:
            return '@#%06o' % m.read_word(pc), pc + 2
        return '(@%s)+' % R[reg], pc
    if mode == 4:
        return '-%s' % R[reg], pc
    if mode == 5:
        return '@-%s' % R[reg], pc
    x = m.read_word(pc)
    if reg == 7:
        if mode == 6:
            return '%06o(PC)' % x, pc + 2
        return '@%06o(PC)' % x, pc + 2
    if mode == 6:
        return '%06o(%s)' % (x, R[reg]), pc + 2
    return '@%06o(%s)' % (x, R[reg]), pc + 2


def disasm_one(m, addr):
    w = m.read_word(addr)
    pc = (addr + 2) & 0xFFFF
    op4 = (w >> 12) & 0xF
    if op4 in DBL:
        byte = op4 in (9, 10, 11, 12, 13)
        s, pc = operand(m, (w >> 6) & 0x3F, pc, byte)
        d, pc = operand(m, w & 0x3F, pc, byte)
        return '%s %s,%s' % (DBL[op4], s, d), pc
    if op4 == 7:
        reg = (w >> 6) & 7
        off = w & 0x3F
        return 'SOB %s,.-%06o' % (R[reg], off * 2), pc
    hb = (w >> 8) & 0xFF
    if hb in BR and (op4 == 0 or op4 == 8):
        off = w & 0xFF
        if off & 0x80:
            off -= 0x100
        return '%s .%+06o' % (BR[hb], off * 2), pc
    if w == 0:
        return 'HALT', pc
    if w == 1:
        return 'WAIT', pc
    if w == 2:
        return 'RTI', pc
    if w == 0o22:
        return 'RCPC', pc
    if w == 0o24:
        return 'RCPS', pc
    if w == 0o32:
        return 'WCPC', pc
    if w == 0o34:
        return 'WCPS', pc
    if w == 0o12:
        return 'GO', pc
    if 0x40 <= w <= 0x7F:
        d, pc = operand(m, w & 0x3F, pc)
        return 'JMP %s' % d, pc
    if 0x80 <= w <= 0x87:
        return 'RTS %s' % R[w & 7], pc
    if (w & 0xFE00) == 0x0800:
        reg = (w >> 6) & 7
        d, pc = operand(m, w & 0x3F, pc)
        return 'JSR %s,%s' % (R[reg], d), pc
    if 0xA0 <= w <= 0xAF or 0xB0 <= w <= 0xBF:
        return 'FLAGOP %06o' % w, pc
    byte = bool(w & 0x8000)
    base = w & 0x7FC0
    if base in SGL:
        d, pc = operand(m, w & 0x3F, pc, byte)
        return '%s%s %s' % (SGL[base], 'B' if byte else '', d), pc
    return '.WORD %06o' % w, pc


def disasm_range(m, start, end):
    addr = start
    while addr < end:
        text, nxt = disasm_one(m, addr)
        print('%06o: %06o  %s' % (addr, m.read_word(addr), text))
        if nxt <= addr:
            break
        addr = nxt
