"""Lista inicial de valores a analizar.

Es una semilla amplia: el motor descarga cada uno y descarta los que no cumplen
los filtros del documento de criterios (capitalización, años subiendo el
dividendo, rentabilidad mínima). Añadir un ticker aquí basta para que entre.
"""

ACCIONES = """
ABBV ABT ADM ADP AFL AMGN AMP AOS APD ATO AVGO AWK BAC BDX BEN BK BLK BMY BR
CAH CAT CB CBSH CHD CHRW CINF CL CLX CMCSA CME CMI COST CSCO CSX CTAS CVX
D DCI DE DFS DGX DHR DOV DPZ DUK ECL ED EIX EMR ES ETN ETR EVRG EXPD FAST
FDS FITB FNF GD GILD GIS GPC GS GWW HD HIG HON HPQ HRL HSY HUBB IBM ICE INTU
ITW JKHY JNJ JPM K KMB KO KR LECO LHX LIN LMT LOW LRCX MA MCD MCHP MDLZ MDT
MET MKC MMC MMM MO MRK MS MSFT MSI NDAQ NEE NKE NOC NSC NUE NXPI ORCL OKE
PAYX PEP PFE PG PH PM PNC PNR POOL PPG PRU PSX QCOM RJF ROK ROP RPM RSG
RTX SBUX SCHW SEIC SHW SJM SNA SO SPGI SRE SWK SYK SYY T TGT TROW TRV TSCO
TXN UNH UNP UPS USB V VZ WEC WM WMT WSM XEL XOM ZTS
ALB BBY CMS CVS EQT FIS HAS IP IPG KDP KHC LNT MAS OMC PCAR PFG PNW SNV
STT TAP TEL TPR TSN UGI UMBF WSO WTRG
""".split()

REITS = """
O ADC NNN VICI PLD AMT CCI EQIX PSA EXR ARE AVB EQR ESS MAA CPT UDR FRT REG
KIM SPG WPC STAG REXR CUBE INVH SUI ELS WELL VTR DLR IRM EPR NSA
""".split()

ETFS = """
SCHD VIG DGRO VYM HDV NOBL SDY DVY SPYD DGRW FDVV RDVY VIGI SCHY JEPI
""".split()


# Valores de la cartera de Unai que no están en las listas anteriores:
# se descargan siempre para que Mi cartera tenga cotización y dividendo.
CARTERA = "PHG NVDA META MAIN BAM ITX.MC".split()  # ITX.MC = Inditex en Madrid, se pasa a dólares


def todos():
    """Devuelve [(ticker, tipo_esperado)]; el tipo real se confirma al descargar."""
    vistos = set()
    salida = []
    for lista, tipo in ((ACCIONES, "accion"), (REITS, "reit"), (ETFS, "etf"), (CARTERA, "accion")):
        for t in lista:
            if t not in vistos:
                vistos.add(t)
                salida.append((t, tipo))
    return salida
