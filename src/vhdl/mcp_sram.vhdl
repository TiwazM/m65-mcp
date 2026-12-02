-- mcp_sram: the M65-MCP's state memory, a lane of it (MCP-4, src/mcp/MCP4.md):
-- block RAM with one port that writes or reads (the unit's: stores, loads,
-- and the window's writes) and one that reads (the window, for the bus).
--
-- Port A's read is registered twice: the block RAM's own output register,
-- and one more after it (a memory of this size is many block RAMs, and what
-- selects among them should not be on the path into the datapath). a_rdata
-- is the word at a_addr three clocks after a_addr was given: the address is
-- taken at the first edge, a_q has the word after the second, a_rdata after
-- the third. Port B reads as mcp_ram does: the word after one edge. A read
-- of a place written in the same clock at port A gives the old word at both
-- ports. It starts as zeros.

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

entity mcp_sram is
  generic (
    AW : integer;                    -- address bits
    DW : integer                     -- data bits
    );
  port (
    clock   : in  std_logic;
    a_we    : in  std_logic;
    a_addr  : in  unsigned(AW - 1 downto 0);
    a_wdata : in  std_logic_vector(DW - 1 downto 0);
    a_rdata : out std_logic_vector(DW - 1 downto 0);
    b_addr  : in  unsigned(AW - 1 downto 0);
    b_rdata : out std_logic_vector(DW - 1 downto 0)
    );
end mcp_sram;

architecture rtl of mcp_sram is
  type ram_t is array (0 to 2**AW - 1) of std_logic_vector(DW - 1 downto 0);
  signal ram : ram_t := (others => (others => '0'));
  attribute ram_style : string;
  attribute ram_style of ram : signal is "block";
  signal a_q : std_logic_vector(DW - 1 downto 0) := (others => '0');
begin
  process (clock)
  begin
    if rising_edge(clock) then
      if a_we = '1' then
        ram(to_integer(a_addr)) <= a_wdata;
      end if;
      a_q <= ram(to_integer(a_addr));
      a_rdata <= a_q;
      b_rdata <= ram(to_integer(b_addr));
    end if;
  end process;
end rtl;
