from enum import Enum


class EstadoTarefa(Enum):
    NOVA = "NOVA"
    PRONTA = "PRONTA"
    EXECUTANDO = "EXECUTANDO"
    SUSPENSA = "SUSPENSA"
    AGUARDANDO = "AGUARDANDO"
    FINALIZADA = "FINALIZADA"
