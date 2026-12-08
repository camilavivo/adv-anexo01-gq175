from pydantic import BaseModel, Field, StrictBool
class ItemDesc(BaseModel):
    item: str = Field(min_length=1,max_length=300)
    descricao: str = Field(min_length=1,max_length=20000)
class Payload(BaseModel):
    nome_produto: str = Field(min_length=1,max_length=200)
    tabela3_simplificada: list[ItemDesc] = Field(min_length=22,max_length=22)
    tabela4_simplificada: list[ItemDesc] = Field(min_length=6,max_length=6)
    racional_aprovado: StrictBool
    pendencias_criticas: StrictBool
    def validar_liberacao(self):
        if not self.racional_aprovado or self.pendencias_criticas:
            raise ValueError('Geracao bloqueada: aprovacao expressa e ausencia de pendencias criticas exigidas')
