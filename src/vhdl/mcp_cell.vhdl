-- mcp_cell: the M65-MCP's cell unit (MCP-4, src/mcp/MCP4.md, "Stage 3").
--
-- It steps a region of the state memory in blocks of 2 x 2 cells, a byte a
-- cell: the low 3 bits the material, the upper 5 the grain's own. A block's
-- four materials and three more bits (each a coin, a rare bit, the step's
-- cut or its flag) are the address into the table, 32,768 entries of 18
-- bits: the four new materials, which old cell each new cell's five bits
-- come from, and an event. A record for each material says what a cell that
-- has just become it starts with, whether a step counts its five bits down
-- or up (without and with the event), and what it becomes when the count
-- runs out. The model's stage 7 (src/mcp/model/mcp_model.c, cell_step) is
-- the same thing in C, and this is checked against it.
--
-- While a CSTEP runs the unit has the state memory's port. A word of each
-- of a pair's two lines is read and both are written back: four accesses
-- for two blocks, one a clock, the reads of the next words going out while
-- the blocks of the last are on their way through:
--
--   clock 0, 1    the reads of a word of each line go out
--   clock 3, 4    their words are here
--   clock 4, 5    the two blocks into the pipeline (cut 1: the block across
--                 the last word and this one, then the block inside this one)
--   e0            the generator goes on; the table's address
--   e1, e2        the table's entry (its port's two registers)
--   e3            the materials, the five bits from where the entry says
--   e4            what the records make of them: the new cells
--   then          the words put together again and written, a pair in each
--                 fourth clock's two write places
--
-- Every block's result comes from the cells as they were: a cell is in one
-- block only, so nothing waits for anything. Between two steps the pipeline
-- runs empty.

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

entity mcp_cell is
  port (
    clock   : in  std_logic;
    reset   : in  std_logic;                     -- MRESET: all but the table and the records
    -- CSTEP: the region's first word, the first step's cut, the flag, the
    -- steps (0: 256). active from the clock after start until the last
    -- step's last write is in the memory; done with its last clock; changed
    -- then says whether any block did
    start   : in  std_logic;
    s_ptr   : in  unsigned(14 downto 0);
    s_cut   : in  std_logic;
    s_flag  : in  std_logic;
    s_n     : in  unsigned(7 downto 0);
    active  : out std_logic;
    done    : out std_logic;
    changed : out std_logic;
    -- CSET: register d = v
    set_we  : in  std_logic;
    set_d   : in  unsigned(2 downto 0);
    set_v   : in  unsigned(11 downto 0);
    -- the state memory's port while active: m_rdata is the word at m_addr
    -- three clocks after m_addr was given
    m_addr  : out unsigned(14 downto 0);
    m_we    : out std_logic_vector(3 downto 0);
    m_wdata : out std_logic_vector(31 downto 0);
    m_rdata : in  std_logic_vector(31 downto 0);
    -- the cell page, $020-$05F (r_addr: the offset's low 7 bits)
    r_we    : in  std_logic;
    r_addr  : in  unsigned(6 downto 0);
    r_wdata : in  unsigned(7 downto 0);
    r_rdata : out unsigned(7 downto 0)
    );
end mcp_cell;

architecture rtl of mcp_cell is

  constant SEED : unsigned(31 downto 0) := x"2545F491";

  -- which old cell each new cell's five bits come from: the 24 orders of
  -- (0, 1, 2, 3), the smallest first
  type perm_t is array (0 to 3) of natural range 0 to 3;
  type perms_t is array (0 to 23) of perm_t;
  constant PERMS : perms_t := (
    (0,1,2,3), (0,1,3,2), (0,2,1,3), (0,2,3,1), (0,3,1,2), (0,3,2,1),
    (1,0,2,3), (1,0,3,2), (1,2,0,3), (1,2,3,0), (1,3,0,2), (1,3,2,0),
    (2,0,1,3), (2,0,3,1), (2,1,0,3), (2,1,3,0), (2,3,0,1), (2,3,1,0),
    (3,0,1,2), (3,0,2,1), (3,1,0,2), (3,1,2,0), (3,2,0,1), (3,2,1,0));

  function xs(x : unsigned(31 downto 0)) return unsigned is
    variable v : unsigned(31 downto 0);
  begin
    v := x xor shift_left(x, 13);
    v := v xor shift_right(v, 17);
    v := v xor shift_left(v, 5);
    return v;
  end function;

  -- the registers CSET writes
  signal cwords, cstride : unsigned(11 downto 0) := to_unsigned(40, 12);
  signal cpairs : unsigned(11 downto 0) := to_unsigned(50, 12);
  signal csel : unsigned(5 downto 0) := "010000";
  signal crate : unsigned(11 downto 0) := x"444";
  -- the materials' records (bits 7, 15 and 19-23 are not kept)
  type recs_t is array (0 to 7) of std_logic_vector(23 downto 0);
  signal recs : recs_t := (others => (others => '0'));
  signal gen : unsigned(31 downto 0) := SEED;
  signal chg : unsigned(15 downto 0) := (others => '0');

  -- the table: its bus side (CTPTR, CTDATA) and the walk's lookups share the
  -- port that writes; the other port reads the entry at CTPTR for the bus
  signal ctptr : unsigned(14 downto 0) := (others => '0');
  signal ctn : natural range 0 to 3 := 0;
  signal ctbuf : std_logic_vector(23 downto 0) := (others => '0');
  signal t_we : std_logic := '0';
  signal t_wadr : unsigned(14 downto 0) := (others => '0');
  signal t_wdat : std_logic_vector(17 downto 0) := (others => '0');
  signal t_addr, t_look : unsigned(14 downto 0);
  signal t_entry, t_bus : std_logic_vector(17 downto 0);

  -- a block on its way
  type bytes_t is array (0 to 3) of std_logic_vector(7 downto 0);
  constant K_LO : natural := 0;                   -- cut 0: a word's cells 0, 1
  constant K_HI : natural := 1;                   -- cut 0: its cells 2, 3
  constant K_ACROSS : natural := 2;               -- cut 1: the last word's cell 3 and this word's cell 0
  constant K_IN : natural := 3;                   -- cut 1: this word's cells 1, 2
  type tag_t is record
    valid : std_logic;
    kind : natural range 0 to 3;
    first, last : std_logic;                      -- (K_IN: the line's first word, its last)
    adr : unsigned(14 downto 0);                  -- this word's address in the pair's first line
    side : std_logic_vector(31 downto 0);         -- (K_IN: the first line's cell 0, the second's, their cells 3)
  end record;
  constant TAG_NONE : tag_t := (valid => '0', kind => 0, first => '0', last => '0', adr => (others => '0'),
                                side => (others => '0'));
  type stage_t is record
    tag : tag_t;
    old : bytes_t;
    rnd : std_logic_vector(4 downto 0);
  end record;
  constant STAGE_NONE : stage_t := (tag => TAG_NONE, old => (others => (others => '0')), rnd => (others => '0'));
  signal e0, e1, e2 : stage_t := STAGE_NONE;
  type m4_t is array (0 to 3) of std_logic_vector(2 downto 0);
  type v4_t is array (0 to 3) of unsigned(4 downto 0);
  type stage3_t is record
    tag : tag_t;
    old : bytes_t;
    rnd : std_logic_vector(4 downto 0);
    m : m4_t;
    v : v4_t;
    became : std_logic_vector(3 downto 0);
    ev : std_logic;
  end record;
  signal e3 : stage3_t := (tag => TAG_NONE, old => (others => (others => '0')), rnd => (others => '0'),
                           m => (others => "000"), v => (others => "00000"), became => "0000", ev => '0');
  signal e4_tag : tag_t := TAG_NONE;
  signal e4_new : bytes_t := (others => (others => '0'));

  -- the walk
  type st_t is (S_IDLE, S_BEGIN, S_READ, S_DRAIN, S_NEXT);
  signal st : st_t := S_IDLE;
  signal ptr0 : unsigned(14 downto 0) := (others => '0');
  signal cut, flag : std_logic := '0';
  signal nleft : unsigned(8 downto 0) := (others => '0');
  signal ph : natural range 0 to 3 := 0;
  signal reading : std_logic := '0';
  signal la, ra : unsigned(14 downto 0) := (others => '0');   -- the pair's first line; this word in it
  signal pleft, wleft : unsigned(12 downto 0) := (others => '0');
  signal dcnt : natural range 0 to 3 := 0;
  -- the reads on their way: what the word that comes back is
  type rtag_t is record
    valid, isb, first, last : std_logic;
    adr : unsigned(14 downto 0);
  end record;
  constant RT_NONE : rtag_t := (valid => '0', isb => '0', first => '0', last => '0', adr => (others => '0'));
  signal rt1, rt2, rt3 : rtag_t := RT_NONE;
  signal wa_r, wb_r : std_logic_vector(31 downto 0) := (others => '0');
  signal w_first, w_last : std_logic := '0';
  signal w_adr : unsigned(14 downto 0) := (others => '0');
  signal yv : std_logic := '0';                   -- the pair's second block goes in next clock
  signal pa3, pb3 : std_logic_vector(7 downto 0) := (others => '0');   -- cut 1: the last word's cells 3
  -- the words being put together again
  signal ca, cb : std_logic_vector(23 downto 0) := (others => '0');
  -- the words to write: a pair in each fourth clock's two write places
  type fadr_t is array (0 to 3) of unsigned(14 downto 0);
  type fdat_t is array (0 to 3) of std_logic_vector(31 downto 0);
  signal f_adr : fadr_t := (others => (others => '0'));
  signal f_da, f_db : fdat_t := (others => (others => '0'));
  signal f_head, f_tail : unsigned(1 downto 0) := "00";
  signal f_count : natural range 0 to 4 := 0;
  signal wrb : std_logic := '0';
  signal wb_adr : unsigned(14 downto 0) := (others => '0');
  signal wb_dat : std_logic_vector(31 downto 0) := (others => '0');
  signal m_we_r : std_logic_vector(3 downto 0) := "0000";
  signal m_addr_r : unsigned(14 downto 0) := (others => '0');
  signal m_wdata_r : std_logic_vector(31 downto 0) := (others => '0');
  signal active_r, done_r : std_logic := '0';

  function num(v : unsigned(11 downto 0)) return unsigned is     -- (0 is 4,096)
  begin
    if v = 0 then
      return to_unsigned(4096, 13);
    end if;
    return '0' & v;
  end function;

  -- the five bits of a cell that has just become the material of record r
  function born(r : std_logic_vector(23 downto 0); v : unsigned(4 downto 0);
                rnd : std_logic_vector(4 downto 0)) return unsigned is
  begin
    case r(6 downto 5) is
      when "01" => return unsigned(r(4 downto 0));
      when "10" => return unsigned(rnd and r(4 downto 0));
      when others => return v;
    end case;
  end function;

begin

  table : entity work.mcp_sram generic map (AW => 15, DW => 18)
    port map (clock => clock, a_we => t_we, a_addr => t_addr, a_wdata => t_wdat, a_rdata => t_entry,
              b_addr => ctptr, b_rdata => t_bus);
  t_addr <= t_wadr when t_we = '1' else t_look;

  -- the table's address for the block in e0: its materials, and the three
  -- more bits from the generator as it will be after this block
  process (e0, gen, csel, crate, cut, flag)
    variable xn : unsigned(31 downto 0);
    variable byte : unsigned(7 downto 0);
    variable n : natural range 0 to 7;
    variable b, rare : std_logic;
    variable sel2 : unsigned(1 downto 0);
    variable a : unsigned(14 downto 0);
  begin
    xn := xs(gen);
    for j in 0 to 3 loop
      a(3 * j + 2 downto 3 * j) := unsigned(e0.old(j)(2 downto 0));
    end loop;
    for j in 0 to 2 loop
      byte := xn(8 * j + 7 downto 8 * j);
      n := to_integer(crate(4 * j + 2 downto 4 * j));
      rare := '1';
      for i in 0 to 6 loop
        if i < n and byte(i) = '1' then
          rare := '0';
        end if;
      end loop;
      sel2 := csel(2 * j + 1 downto 2 * j);
      case sel2 is
        when "00" => b := byte(7);
        when "01" => b := rare;
        when "10" => b := cut;
        when others => b := flag;
      end case;
      a(12 + j) := b;
    end loop;
    t_look <= a;
  end process;

  m_we <= m_we_r;
  m_addr <= m_addr_r;
  m_wdata <= m_wdata_r;
  active <= active_r;
  done <= done_r;
  changed <= '0' when chg = 0 else '1';

  process (clock)
    variable xn : unsigned(31 downto 0);
    variable pn : natural range 0 to 31;
    variable from : perm_t;
    variable sb : std_logic_vector(7 downto 0);
    variable r : std_logic_vector(23 downto 0);
    variable what : std_logic_vector(1 downto 0);
    variable m2 : std_logic_vector(2 downto 0);
    variable v2 : unsigned(4 downto 0);
    variable nb : bytes_t;
    variable differ : boolean;
    variable push : boolean;
    variable p_adr : unsigned(14 downto 0);
    variable p_da, p_db : std_logic_vector(31 downto 0);
    variable b0a, b0b : std_logic_vector(7 downto 0);
    variable fc : natural range 0 to 5;
    variable s15 : unsigned(14 downto 0);
    variable empty : boolean;
    variable k : natural range 0 to 7;
  begin
    if rising_edge(clock) then
      done_r <= '0';
      t_we <= '0';
      m_we_r <= "0000";
      s15 := resize(num(cstride), 15);

      -- CSET
      if set_we = '1' then
        case to_integer(set_d) is
          when 0 => cwords <= set_v;
          when 1 => cpairs <= set_v;
          when 2 => cstride <= set_v;
          when 3 => csel <= set_v(5 downto 0);
          when 4 => crate <= set_v and x"777";
          when others => null;
        end case;
      end if;

      -- the cell page written
      if r_we = '1' then
        if r_addr = "0100000" then                          -- $020: CTPTR
          ctptr(7 downto 0) <= r_wdata;
          ctn <= 0;
        elsif r_addr = "0100001" then
          ctptr(14 downto 8) <= r_wdata(6 downto 0);
          ctn <= 0;
        elsif r_addr(6 downto 2) = "01001" then              -- $024-$027: CTDATA, all one port
          if ctn = 3 then                                    -- (the fourth byte is not kept)
            t_we <= '1';
            t_wadr <= ctptr;
            t_wdat <= ctbuf(17 downto 0);
            ctptr <= ctptr + 1;
            ctn <= 0;
          else
            ctbuf(8 * ctn + 7 downto 8 * ctn) <= std_logic_vector(r_wdata);
            ctn <= ctn + 1;
          end if;
        elsif r_addr(6 downto 2) = "01010" then              -- $028-$02B: CSEED
          k := to_integer(r_addr(1 downto 0));
          gen(8 * k + 7 downto 8 * k) <= r_wdata;
        elsif r_addr(6 downto 5) = "10" then                 -- $040-$05F: the materials' records
          k := to_integer(r_addr(4 downto 2));
          case r_addr(1 downto 0) is
            when "00" => recs(k)(6 downto 0) <= std_logic_vector(r_wdata(6 downto 0));
            when "01" => recs(k)(14 downto 8) <= std_logic_vector(r_wdata(6 downto 0));
            when "10" => recs(k)(18 downto 16) <= std_logic_vector(r_wdata(2 downto 0));
            when others => null;
          end case;
        end if;
      end if;

      -- ---- the pipeline ----
      -- e0 -> e1 -> e2: the generator goes on once for every block
      xn := xs(gen);
      e1 <= e0;
      e1.rnd <= std_logic_vector(xn(28 downto 24));
      if e0.tag.valid = '1' then
        gen <= xn;
      end if;
      e2 <= e1;
      -- e2 -> e3: the entry: the materials, the five bits from where it says
      pn := to_integer(unsigned(t_entry(16 downto 12)));
      if pn > 23 then
        pn := 0;
      end if;
      from := PERMS(pn);
      e3.tag <= e2.tag;
      e3.old <= e2.old;
      e3.rnd <= e2.rnd;
      e3.ev <= t_entry(17);
      for j in 0 to 3 loop
        sb := e2.old(from(j));
        e3.m(j) <= t_entry(3 * j + 2 downto 3 * j);
        e3.v(j) <= unsigned(sb(7 downto 3));
        if t_entry(3 * j + 2 downto 3 * j) /= sb(2 downto 0) then
          e3.became(j) <= '1';
        else
          e3.became(j) <= '0';
        end if;
      end loop;
      -- e3 -> e4: what the records make of them
      differ := false;
      for j in 0 to 3 loop
        r := recs(to_integer(unsigned(e3.m(j))));
        m2 := e3.m(j);
        v2 := e3.v(j);
        if e3.became(j) = '1' then
          v2 := born(r, e3.v(j), e3.rnd);
        else
          if e3.ev = '1' then what := r(11 downto 10); else what := r(9 downto 8); end if;
          if what = "01" then
            if e3.v(j) /= 0 then
              v2 := e3.v(j) - 1;
            elsif r(14 downto 12) /= e3.m(j) then
              m2 := r(14 downto 12);
              v2 := born(recs(to_integer(unsigned(m2))), e3.v(j), e3.rnd);
            end if;
          elsif what = "10" then
            if e3.v(j) /= 31 then
              v2 := e3.v(j) + 1;
            elsif r(18 downto 16) /= e3.m(j) then
              m2 := r(18 downto 16);
              v2 := born(recs(to_integer(unsigned(m2))), e3.v(j), e3.rnd);
            end if;
          end if;
        end if;
        nb(j) := std_logic_vector(v2) & m2;
        if nb(j) /= e3.old(j) then
          differ := true;
        end if;
      end loop;
      e4_tag <= e3.tag;
      e4_new <= nb;
      if e3.tag.valid = '1' and differ and chg /= x"FFFF" then
        chg <= chg + 1;
      end if;

      -- the words put together again from e4, and into the line to be written
      push := false;
      p_adr := e4_tag.adr;
      p_da := (others => '0');
      p_db := (others => '0');
      if e4_tag.valid = '1' then
        case e4_tag.kind is
          when K_LO =>
            ca(15 downto 0) <= e4_new(1) & e4_new(0);
            cb(15 downto 0) <= e4_new(3) & e4_new(2);
          when K_HI =>
            push := true;
            p_da := e4_new(1) & e4_new(0) & ca(15 downto 0);
            p_db := e4_new(3) & e4_new(2) & cb(15 downto 0);
          when K_ACROSS =>                                  -- the last word is whole; this one's cell 0
            push := true;
            p_adr := e4_tag.adr - 1;
            p_da := e4_new(0) & ca;
            p_db := e4_new(2) & cb;
            ca(7 downto 0) <= e4_new(1);
            cb(7 downto 0) <= e4_new(3);
          when others =>                                    -- K_IN: this word's cells 1, 2
            if e4_tag.first = '1' then
              b0a := e4_tag.side(7 downto 0);
              b0b := e4_tag.side(15 downto 8);
            else
              b0a := ca(7 downto 0);
              b0b := cb(7 downto 0);
            end if;
            ca <= e4_new(1) & e4_new(0) & b0a;
            cb <= e4_new(3) & e4_new(2) & b0b;
            if e4_tag.last = '1' then
              push := true;
              p_da := e4_tag.side(23 downto 16) & e4_new(1) & e4_new(0) & b0a;
              p_db := e4_tag.side(31 downto 24) & e4_new(3) & e4_new(2) & b0b;
            end if;
        end case;
      end if;
      fc := f_count;
      if push then
        f_adr(to_integer(f_tail)) <= p_adr;
        f_da(to_integer(f_tail)) <= p_da;
        f_db(to_integer(f_tail)) <= p_db;
        f_tail <= f_tail + 1;
        fc := fc + 1;
        -- synthesis translate_off
        assert f_count < 4 report "mcp_cell: more words to write than there is room for" severity failure;
        -- synthesis translate_on
      end if;

      -- the words that come back from the memory, and their blocks into e0
      rt2 <= rt1;
      rt3 <= rt2;
      rt1 <= RT_NONE;
      e0.tag.valid <= '0';
      yv <= '0';
      if rt3.valid = '1' and rt3.isb = '0' then
        wa_r <= m_rdata;
        w_first <= rt3.first;
        w_last <= rt3.last;
        w_adr <= rt3.adr;
      end if;
      if rt3.valid = '1' and rt3.isb = '1' then             -- the pair's first block
        wb_r <= m_rdata;
        yv <= '1';
        e0.tag <= TAG_NONE;
        e0.tag.adr <= w_adr;
        if cut = '0' then
          e0.tag.valid <= '1';
          e0.tag.kind <= K_LO;
          e0.old <= (wa_r(7 downto 0), wa_r(15 downto 8), m_rdata(7 downto 0), m_rdata(15 downto 8));
        else
          e0.tag.valid <= not w_first;
          e0.tag.kind <= K_ACROSS;
          e0.old <= (pa3, wa_r(7 downto 0), pb3, m_rdata(7 downto 0));
        end if;
      end if;
      if yv = '1' then                                       -- and its second
        e0.tag <= TAG_NONE;
        e0.tag.valid <= '1';
        e0.tag.adr <= w_adr;
        if cut = '0' then
          e0.tag.kind <= K_HI;
          e0.old <= (wa_r(23 downto 16), wa_r(31 downto 24), wb_r(23 downto 16), wb_r(31 downto 24));
        else
          e0.tag.kind <= K_IN;
          e0.tag.first <= w_first;
          e0.tag.last <= w_last;
          e0.tag.side <= wb_r(31 downto 24) & wa_r(31 downto 24) & wb_r(7 downto 0) & wa_r(7 downto 0);
          e0.old <= (wa_r(15 downto 8), wa_r(23 downto 16), wb_r(15 downto 8), wb_r(23 downto 16));
          pa3 <= wa_r(31 downto 24);
          pb3 <= wb_r(31 downto 24);
        end if;
      end if;

      -- ---- the walk: the memory's port, a clock in four for each of a
      -- word's two reads and of a word's two writes ----
      case st is
        when S_IDLE =>
          if start = '1' then
            ptr0 <= s_ptr;
            cut <= s_cut;
            flag <= s_flag;
            if s_n = 0 then
              nleft <= to_unsigned(256, 9);
            else
              nleft <= '0' & s_n;
            end if;
            chg <= (others => '0');
            active_r <= '1';
            st <= S_BEGIN;
          end if;
        when S_BEGIN =>                                      -- a step: its first line, its pairs of lines
          ph <= 0;
          dcnt <= 0;
          if cut = '1' then
            la <= ptr0 + s15;
            ra <= ptr0 + s15;
            pleft <= num(cpairs) - 1;
          else
            la <= ptr0;
            ra <= ptr0;
            pleft <= num(cpairs);
          end if;
          wleft <= num(cwords);
          if cut = '1' and num(cpairs) = 1 then              -- (cut 1 of one pair of lines: no block)
            reading <= '0';
            st <= S_DRAIN;
          else
            reading <= '1';
            st <= S_READ;
          end if;
        when S_READ | S_DRAIN =>
          if ph = 3 then ph <= 0; else ph <= ph + 1; end if;
          if ph = 0 and reading = '1' then                   -- the word of the pair's first line
            m_addr_r <= ra;
            rt1.valid <= '1';
            rt1.isb <= '0';
            rt1.adr <= ra;
            if wleft = num(cwords) then rt1.first <= '1'; else rt1.first <= '0'; end if;
            if wleft = 1 then rt1.last <= '1'; else rt1.last <= '0'; end if;
          elsif ph = 1 and reading = '1' then                -- and of its second
            m_addr_r <= ra + s15;
            rt1.valid <= '1';
            rt1.isb <= '1';
            if wleft = 1 then                                -- the pair of lines is through
              wleft <= num(cwords);
              if pleft = 1 then
                reading <= '0';
                st <= S_DRAIN;
              else
                pleft <= pleft - 1;
                la <= la + s15 + s15;
                ra <= la + s15 + s15;
              end if;
            else
              wleft <= wleft - 1;
              ra <= ra + 1;
            end if;
          elsif ph = 2 and f_count /= 0 then                 -- a word of the first line written
            m_addr_r <= f_adr(to_integer(f_head));
            m_we_r <= "1111";
            m_wdata_r <= f_da(to_integer(f_head));
            wrb <= '1';
            wb_adr <= f_adr(to_integer(f_head)) + s15;
            wb_dat <= f_db(to_integer(f_head));
            f_head <= f_head + 1;
            fc := fc - 1;
          elsif ph = 3 and wrb = '1' then                    -- and of the second
            m_addr_r <= wb_adr;
            m_we_r <= "1111";
            m_wdata_r <= wb_dat;
            wrb <= '0';
          end if;
          -- the step is over when nothing is on its way any more and the
          -- last write is in the memory
          empty := reading = '0' and rt1.valid = '0' and rt2.valid = '0' and rt3.valid = '0' and yv = '0'
                   and e0.tag.valid = '0' and e1.tag.valid = '0' and e2.tag.valid = '0' and e3.tag.valid = '0'
                   and e4_tag.valid = '0' and f_count = 0 and wrb = '0' and m_we_r = "0000";
          if st = S_DRAIN and empty then
            if dcnt = 1 then
              st <= S_NEXT;
            else
              dcnt <= dcnt + 1;
            end if;
          else
            dcnt <= 0;
          end if;
        when S_NEXT =>
          if nleft = 1 then
            st <= S_IDLE;
            active_r <= '0';
            done_r <= '1';
          else
            nleft <= nleft - 1;
            cut <= not cut;
            st <= S_BEGIN;
          end if;
      end case;
      f_count <= fc;

      if reset = '1' then
        cwords <= to_unsigned(40, 12);
        cpairs <= to_unsigned(50, 12);
        cstride <= to_unsigned(40, 12);
        csel <= "010000";
        crate <= x"444";
        gen <= SEED;
        chg <= (others => '0');
        ctptr <= (others => '0');
        ctn <= 0;
        t_we <= '0';
        st <= S_IDLE;
        active_r <= '0';
        done_r <= '0';
        reading <= '0';
        m_we_r <= "0000";
        wrb <= '0';
        yv <= '0';
        rt1 <= RT_NONE;
        rt2 <= RT_NONE;
        rt3 <= RT_NONE;
        e0.tag.valid <= '0';
        e1.tag.valid <= '0';
        e2.tag.valid <= '0';
        e3.tag.valid <= '0';
        e4_tag.valid <= '0';
        f_head <= "00";
        f_tail <= "00";
        f_count <= 0;
      end if;
    end if;
  end process;

  -- the cell page read
  process (r_addr, ctptr, t_bus, gen, chg, cwords, cpairs, cstride, csel, crate, recs)
    variable v : unsigned(7 downto 0);
    variable w : unsigned(15 downto 0);
    variable k : natural range 0 to 7;
  begin
    v := x"00";
    if r_addr = "0100000" then
      v := ctptr(7 downto 0);
    elsif r_addr = "0100001" then
      v := '0' & ctptr(14 downto 8);
    elsif r_addr(6 downto 2) = "01001" then                  -- CTDATA: the entry at CTPTR
      case r_addr(1 downto 0) is
        when "00" => v := unsigned(t_bus(7 downto 0));
        when "01" => v := unsigned(t_bus(15 downto 8));
        when "10" => v := "000000" & unsigned(t_bus(17 downto 16));
        when others => v := x"00";
      end case;
    elsif r_addr(6 downto 2) = "01010" then                  -- CSEED
      k := to_integer(r_addr(1 downto 0));
      v := gen(8 * k + 7 downto 8 * k);
    elsif r_addr = "0101100" then                            -- CCHANGED
      v := chg(7 downto 0);
    elsif r_addr = "0101101" then
      v := chg(15 downto 8);
    elsif r_addr(6 downto 4) = "011" and r_addr(3 downto 1) < 5 then   -- $030-$039: what CSET left
      case to_integer(r_addr(3 downto 1)) is
        when 0 => w := x"0" & cwords;
        when 1 => w := x"0" & cpairs;
        when 2 => w := x"0" & cstride;
        when 3 => w := "0000000000" & csel;
        when others => w := x"0" & crate;
      end case;
      if r_addr(0) = '0' then v := w(7 downto 0); else v := w(15 downto 8); end if;
    elsif r_addr(6 downto 5) = "10" then                     -- the records
      k := to_integer(r_addr(4 downto 2));
      case r_addr(1 downto 0) is
        when "00" => v := unsigned(recs(k)(7 downto 0));
        when "01" => v := unsigned(recs(k)(15 downto 8));
        when "10" => v := unsigned(recs(k)(23 downto 16));
        when others => v := x"00";
      end case;
    end if;
    r_rdata <= v;
  end process;

end rtl;
