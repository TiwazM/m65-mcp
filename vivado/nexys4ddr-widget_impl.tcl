
# Incremental builds seem to work not as expected, so we start over!
reimport_files
reset_project

# With the MCP the design does not place by default (80 slices short of the
# A100T's 15,850): a second, area-directed opt_design before placement.
set_property STEPS.PLACE_DESIGN.TCL.PRE [file normalize vivado/nexys4ddr-widget_area.tcl] [get_runs impl_1]

launch_runs synth_1 -jobs 2
wait_on_run synth_1

launch_runs impl_1 -to_step write_bitstream
wait_on_run impl_1
