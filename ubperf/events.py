EVENTS = {
    "pcie": (
        "rx_mwr_flux",
        "tx_mwr_flux",
        "rx_mrd_flux",
        "tx_mrd_flux",
        "rx_cpl_flux",
        "tx_cpl_flux",
    ),
    "ddrc": ("flux_wr", "flux_rd"),
    "hha": ("rx_outer",),
    "sllc": ("tx_data", "rx_data", "tx_req", "rx_req"),
}
BDF = r"0000:([0-9a-f]{2}):([01][0-9a-f])\.([0-7])"
NAMES = {
    "pcie": rf"hisi_pcie\d+_core\d+@{BDF}",
    "ddrc": r"hisi_sccl\d+_ddrc\d+(?:_\d+)?",
    "hha": r"hisi_sccl\d+_hha\d+",
    "sllc": r"hisi_sccl\d+_sllc\d+",
}
