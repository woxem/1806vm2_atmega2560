"""Minimal PDP-11 CPU emulator sufficient to run the ODT monitor.
16-bit words, byte addresses 0..65535.
PSW: C=0x01 V=0x02 Z=0x04 N=0x08; other bits kept opaquely.
"""

C, V, Z, N = 0x01, 0x02, 0x04, 0x08


class Machine:
    def __init__(self):
        self.mem = bytearray(65536)
        self.rx_queue = []      # keyboard bytes -> CPU
        self.tx_buffer = []     # CPU -> terminal bytes
        self.R = [0] * 8
        self.PSW = 0o600
        self.cpc = 0
        self.cpsw = 0
        self.halted = False
        self.trace = False

    # ---------- memory ----------
    def _dl_read(self, addr):
        if addr == 0o177560:                       # RCSR
            return 0x80 if self.rx_queue else 0x00
        if addr == 0o177562:                       # RBUF
            if not self.rx_queue:
                return 0
            return self.rx_queue.pop(0)
        if addr == 0o177564:                       # XMTS
            return 0x80                            # always ready
        return 0

    def _dl_write(self, addr, value):
        if addr == 0o177566:                       # XBUF
            self.tx_buffer.append(value & 0xFF)

    def read_word(self, addr):
        addr &= 0xFFFF
        if 0o177560 <= addr <= 0o177566:
            return self._dl_read(addr)
        return self.mem[addr] | (self.mem[addr + 1] << 8)

    def read_byte(self, addr):
        addr &= 0xFFFF
        if 0o177560 <= addr <= 0o177566:
            if addr & 1:
                return (self._dl_read(addr - 1) >> 8) & 0xFF
            return self._dl_read(addr) & 0xFF
        return self.mem[addr]

    def write_word(self, addr, value):
        addr &= 0xFFFF
        value &= 0xFFFF
        if 0o177560 <= addr <= 0o177566:
            self._dl_write(addr, value)
            return
        self.mem[addr] = value & 0xFF
        self.mem[addr + 1] = (value >> 8) & 0xFF

    def write_byte(self, addr, value):
        addr &= 0xFFFF
        value &= 0xFF
        if 0o177560 <= addr <= 0o177566:
            if addr & 1:
                self._dl_write(addr - 1, value << 8)
            else:
                self._dl_write(addr, value)
            return
        self.mem[addr] = value

    def load_word(self, addr, value):
        self.mem[addr] = value & 0xFF
        self.mem[addr + 1] = (value >> 8) & 0xFF

    def load_image(self, base, words):
        for i, w in enumerate(words):
            self.load_word(base + 2 * i, w)

    # ---------- stack ----------
    def push(self, value):
        self.R[6] = (self.R[6] - 2) & 0xFFFF
        self.write_word(self.R[6], value)

    def pop(self):
        value = self.read_word(self.R[6])
        self.R[6] = (self.R[6] + 2) & 0xFFFF
        return value

    # ---------- flags ----------
    def set_nz(self, result, bits=16):
        result &= (1 << bits) - 1
        sign = 1 << (bits - 1)
        self.PSW = (self.PSW | N) if result & sign else (self.PSW & ~N)
        self.PSW = (self.PSW | Z) if result == 0 else (self.PSW & ~Z)
        return result

    # ---------- addressing ----------
    def ea(self, m, r, byte=False):
        """Return ('reg', r) or ('addr', address); side effects on R/PC."""
        if m == 0:
            return ('reg', r)
        step = 1 if (byte and r != 7) else 2
        if m == 1:
            return ('addr', self.R[r] & 0xFFFF)
        if m == 2:
            a = self.R[r] & 0xFFFF
            self.R[r] = (self.R[r] + step) & 0xFFFF
            return ('addr', a)
        if m == 3:
            a = self.read_word(self.R[r] & 0xFFFF)
            self.R[r] = (self.R[r] + step) & 0xFFFF
            return ('addr', a)
        if m == 4:
            self.R[r] = (self.R[r] - step) & 0xFFFF
            return ('addr', self.R[r])
        if m == 5:
            self.R[r] = (self.R[r] - step) & 0xFFFF
            return ('addr', self.read_word(self.R[r]))
        if m in (6, 7):
            x = self.read_word(self.R[7])
            self.R[7] = (self.R[7] + 2) & 0xFFFF
            a = (self.R[r] + x) & 0xFFFF
            if m == 7:
                a = self.read_word(a)
            return ('addr', a)
        raise Exception('bad mode')

    def read_ea(self, ka, byte=False):
        kind, val = ka
        if kind == 'reg':
            v = self.R[val]
            return (v & 0xFF) if byte else v
        return self.read_byte(val) if byte else self.read_word(val)

    def write_ea(self, ka, value, byte=False):
        kind, val = ka
        value &= 0xFF if byte else 0xFFFF
        if kind == 'reg':
            if byte:
                self.R[val] = (self.R[val] & 0xFF00) | value
            else:
                self.R[val] = value
            return
        if byte:
            self.write_byte(val, value)
        else:
            self.write_word(val, value)

    def get(self, mr, byte=False):
        return self.read_ea(self.ea((mr >> 3) & 7, mr & 7, byte), byte)

    def put(self, mr, value, byte=False):
        self.write_ea(self.ea((mr >> 3) & 7, mr & 7, byte), value, byte)

    # ---------- instructions ----------
    def double_op(self, w, op4):
        names = {1: 'MOV', 2: 'CMP', 3: 'BIT', 4: 'BIC', 5: 'BIS', 6: 'ADD',
                 9: 'MOV', 10: 'CMP', 11: 'BIT', 12: 'BIC', 13: 'BIS', 14: 'SUB'}
        name = names[op4]
        byte = op4 in (9, 10, 11, 12, 13)
        src, dst = (w >> 6) & 0x3F, w & 0x3F
        bits = 8 if byte else 16
        mask = 0xFF if byte else 0xFFFF
        sign = 0x80 if byte else 0x8000
        ka_s = self.ea((src >> 3) & 7, src & 7, byte)
        a = self.read_ea(ka_s, byte)
        ka_d = self.ea((dst >> 3) & 7, dst & 7, byte)
        if name == 'MOV':
            self.set_nz(a, bits)
            self.PSW &= ~V
            self.write_ea(ka_d, a, byte)
            return
        b = self.read_ea(ka_d, byte)
        if name == 'CMP':
            res = (a - b) & mask          # CMP: src - dst
            self.set_nz(res, bits)
            self.PSW &= ~V
            if (a ^ b) & (a ^ res) & sign:
                self.PSW |= V
            self.PSW = (self.PSW | C) if a < b else (self.PSW & ~C)
        elif name == 'BIT':
            self.set_nz(a & b, bits)
            self.PSW &= ~V
        elif name == 'BIC':
            res = b & (~a & mask)
            self.set_nz(res, bits)
            self.PSW &= ~V
            self.write_ea(ka_d, res, byte)
        elif name == 'BIS':
            res = b | a
            self.set_nz(res, bits)
            self.PSW &= ~V
            self.write_ea(ka_d, res, byte)
        elif name == 'ADD':
            res = (b + a) & mask
            self.set_nz(res, bits)
            self.PSW &= ~V
            if (~(a ^ b) & (a ^ res) & sign):
                self.PSW |= V
            self.PSW = (self.PSW | C) if (a + b) > mask else (self.PSW & ~C)
            self.write_ea(ka_d, res, byte)
        elif name == 'SUB':
            res = (b - a) & mask
            self.set_nz(res, bits)
            self.PSW &= ~V
            if (b ^ a) & (b ^ res) & sign:
                self.PSW |= V
            self.PSW = (self.PSW | C) if b < a else (self.PSW & ~C)
            self.write_ea(ka_d, res, byte)

    def single_op(self, w, base, name, byte):
        mr = w & 0x3F
        bits = 8 if byte else 16
        mask = 0xFF if byte else 0xFFFF
        sign = 0x80 if byte else 0x8000
        ka = self.ea((mr >> 3) & 7, mr & 7, byte)
        old = self.read_ea(ka, byte)
        if name == 'CLR':
            res = 0
            self.PSW &= ~(N | V | C)
        elif name == 'COM':
            res = (~old) & mask
            self.PSW &= ~V
            self.PSW |= C
        elif name == 'INC':
            res = (old + 1) & mask
            self.PSW = (self.PSW | V) if old == sign - 1 else (self.PSW & ~V)
        elif name == 'DEC':
            res = (old - 1) & mask
            self.PSW = (self.PSW | V) if old == sign else (self.PSW & ~V)
        elif name == 'NEG':
            res = (-old) & mask
            self.PSW = (self.PSW | V) if old == sign else (self.PSW & ~V)
            self.PSW = (self.PSW | C) if res else (self.PSW & ~C)
        elif name == 'ADC':
            ci = 1 if self.PSW & C else 0
            res = (old + ci) & mask
            self.PSW = (self.PSW | V) if (old == sign - 1 and ci) else (self.PSW & ~V)
            self.PSW = (self.PSW | C) if (old + ci) > mask else (self.PSW & ~C)
        elif name == 'SBC':
            ci = 1 if self.PSW & C else 0
            res = (old - ci - 1) & mask
            self.PSW = (self.PSW | V) if old == sign else (self.PSW & ~V)
            self.PSW = (self.PSW & ~C) if old > ci else (self.PSW | C)
        elif name == 'TST':
            res = old
            self.PSW &= ~(V | C)
        elif name == 'ASR':
            res = ((old >> 1) | (old & sign)) & mask
            self.PSW = (self.PSW | C) if old & 1 else (self.PSW & ~C)
            self.PSW &= ~V
        elif name == 'ASL':
            res = (old << 1) & mask
            c = 1 if old & sign else 0
            self.PSW = (self.PSW | C) if c else (self.PSW & ~C)
            self.set_nz(res, bits)
            self.PSW = (self.PSW | V) if bool(self.PSW & N) != bool(c) else (self.PSW & ~V)
            self.write_ea(ka, res, byte)
            return
        elif name == 'ROL':
            ci = 1 if self.PSW & C else 0
            res = ((old << 1) | ci) & mask
            self.PSW = (self.PSW | C) if old & sign else (self.PSW & ~C)
            self.set_nz(res, bits)
            self.write_ea(ka, res, byte)
            return
        elif name == 'ROR':
            ci = 1 if self.PSW & C else 0
            res = ((old >> 1) | (ci << (bits - 1))) & mask
            self.PSW = (self.PSW | C) if old & 1 else (self.PSW & ~C)
            self.set_nz(res, bits)
            self.write_ea(ka, res, byte)
            return
        self.set_nz(res, bits)
        if name != 'TST':
            self.write_ea(ka, res, byte)

    def step(self):
        if self.halted:
            return
        pc = self.R[7]
        w = self.read_word(pc)
        self.R[7] = (pc + 2) & 0xFFFF
        if self.trace:
            print('PC=%06o W=%06o R0=%06o R1=%06o R2=%06o R3=%06o SP=%06o PSW=%06o' %
                  (pc, w, self.R[0], self.R[1], self.R[2], self.R[3], self.R[6], self.PSW))
        op4 = (w >> 12) & 0xF
        if op4 in (1, 2, 3, 4, 5, 6, 9, 10, 11, 12, 13, 14):
            self.double_op(w, op4)
            return
        hb = (w >> 8) & 0xFF
        p = self.PSW
        branches = {
            0x01: True,                     # BR  000400
            0x02: not (p & Z),              # BNE 001000
            0x03: bool(p & Z),              # BEQ 001400
            0x04: not (bool(p & N) ^ bool(p & V)),   # BGE 002000
            0x05: bool(p & N) ^ bool(p & V),         # BLT 002400
            0x06: not (p & Z) and not (bool(p & N) ^ bool(p & V)),  # BGT 003000
            0x07: bool(p & Z) or (bool(p & N) ^ bool(p & V)),       # BLE 003400
            0x80: not (p & N),              # BPL 100000
            0x81: bool(p & N),              # BMI 100400
            0x82: not (p & C) and not (p & Z),  # BHI 101000
            0x83: bool(p & C) or bool(p & Z),   # BLOS 101400
            0x84: not (p & V),              # BVC 102000
            0x85: bool(p & V),              # BVS 102400
            0x86: not (p & C),              # BHIS/BCC 103000
            0x87: bool(p & C),              # BLO/BCS 103400
        }
        if hb in branches and (op4 == 0 or op4 == 8):
            if branches[hb]:
                off = (w & 0xFF)
                if off & 0x80:
                    off -= 0x100
                self.R[7] = (self.R[7] + off * 2) & 0xFFFF
            return
        if w == 0x0000:                     # HALT
            self.halted = True
            return
        if w == 0x0001:                     # WAIT
            return
        if w == 0o22:                       # RCPC (1801VM2)
            self.R[0] = self.cpc
            return
        if w == 0o24:                       # RCPS (1801VM2)
            self.R[0] = self.cpsw
            return
        if w == 0o32:                       # WCPC (1801VM2)
            self.cpc = self.R[0]
            return
        if w == 0o34:                       # WCPS (1801VM2)
            self.cpsw = self.R[0] & 0x1FF
            return
        if w == 0o12:                       # GO (1801VM2): CPC/CPS -> PC/PSW
            self.R[7] = self.cpc
            self.PSW = self.cpsw
            self.halted = False
            return
        if w == 0x0002:                     # RTI
            old_h = self.PSW & 0o400
            self.R[7] = self.pop()
            new_psw = self.pop()
            if self.R[7] < 0o160000:
                new_psw = (new_psw & ~0o400) | old_h
            self.PSW = new_psw
            return
        if 0x40 <= w <= 0x7F:               # JMP
            kind, val = self.ea((w >> 3) & 7, w & 7)
            self.R[7] = self.R[val] if kind == 'reg' else val
            return
        if 0x80 <= w <= 0x87:               # RTS: PC := R[r]; R[r] := (SP)+
            r = w & 7
            self.R[7] = self.R[r]
            self.R[r] = self.pop()
            return
        if (w & 0xFE00) == 0x0800:          # JSR
            r = (w >> 6) & 7
            kind, val = self.ea((w >> 3) & 7, w & 7)
            target = self.R[val] if kind == 'reg' else val
            self.push(self.R[r])
            self.R[r] = self.R[7]
            self.R[7] = target
            return
        if op4 == 7:                        # SOB
            r = (w >> 6) & 7
            off = w & 0x3F
            self.R[r] = (self.R[r] - 1) & 0xFFFF
            if self.R[r] != 0:
                self.R[7] = (self.R[7] - off * 2) & 0xFFFF
            return
        if 0xA0 <= w <= 0xAF:               # clear flags
            if w & 1: self.PSW &= ~C
            if w & 2: self.PSW &= ~V
            if w & 4: self.PSW &= ~Z
            if w & 8: self.PSW &= ~N
            return
        if 0xB0 <= w <= 0xBF:               # set flags
            if w & 1: self.PSW |= C
            if w & 2: self.PSW |= V
            if w & 4: self.PSW |= Z
            if w & 8: self.PSW |= N
            return
        byte = bool(w & 0x8000)
        base = w & 0x7FC0
        names = {0x0A00: 'CLR', 0x0A40: 'COM', 0x0A80: 'INC', 0x0AC0: 'DEC',
                 0x0B00: 'NEG', 0x0B40: 'ADC', 0x0B80: 'SBC', 0x0BC0: 'TST',
                 0x0C00: 'ROR', 0x0C40: 'ROL', 0x0C80: 'ASR', 0x0CC0: 'ASL'}
        if base not in names:
            raise Exception('unimplemented op %06o at PC=%06o' % (w, pc))
        self.single_op(w, base, names[base], byte)

    def run(self, max_steps=500000):
        n = 0
        while not self.halted and n < max_steps:
            self.step()
            n += 1
        return n
