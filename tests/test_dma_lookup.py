import sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
from workstation import lookup
class ExactDmaMapping(unittest.TestCase):
    def test_conflict(self):
        rows=lookup("USART1_TX TIM1_CH4 DMA")["dma_request_mappings"]
        self.assertEqual([(x["request"],x["channel"]) for x in rows],[("USART1_TX","DMA1_CH4"),("TIM1_CH4","DMA1_CH4")])
    def test_unknown(self):
        rows=lookup("ADC2 DMA")["dma_request_mappings"]
        self.assertEqual(rows[0]["status"],"not in this database")
    def test_non_dma(self):
        self.assertEqual(lookup("TIM1_CH4")["dma_request_mappings"],[])
unittest.main()
