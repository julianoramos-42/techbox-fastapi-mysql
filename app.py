from pymysql.err import IntegrityError
from datetime import datetime, timezone
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Path
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from db import execute, transaction

Nome = Annotated[str, Field(min_length=1, max_length=200)]
Natural = Annotated[int, Field(strict=True, ge=0, le=2**31-1)]
Positivo = Annotated[int, Field(strict=True, ge=1, le=2**31-1)]
Id = Annotated[int, Path(ge=1, le=2**63-1)]
Situacao = Literal["ATIVO", "INATIVO"]


class Entrada(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Cliente(Entrada):
    nome: Nome


class Produto(Cliente):
    preco_centavos: Natural
    estoque: Natural
    situacao: Situacao = "ATIVO"


class Alteracao(Entrada):
    nome: Nome | None = None
    preco_centavos: Natural | None = None
    estoque: Natural | None = None
    situacao: Situacao | None = None

    @model_validator(mode="after")
    def validar_campos(self):
        campos = self.model_dump(exclude_unset=True)
        if not campos or None in campos.values():
            raise ValueError("Informe pelo menos um campo e use valores não nulos.")
        return self


class Item(Entrada):
    produto_id: Positivo
    quantidade: Positivo


class Pedido(Entrada):
    cliente_id: Positivo
    itens: list[Item] = Field(min_length=1)


app = FastAPI(title="TechBox")


def buscar(db, tabela, ident):
    # Os nomes das tabelas vêm exclusivamente dos chamadores internos.
    row = execute(db, f"SELECT * FROM {tabela} WHERE id=%s", (ident,)).fetchone()
    if row is None:
        raise HTTPException(404, f"Registro inexistente em {tabela}.")
    return dict(row)


def aberto(db, ident):
    row = execute(db, "SELECT situacao FROM pedidos WHERE id=%s FOR UPDATE", (ident,)).fetchone()
    if row is None:
        raise HTTPException(404, "Pedido inexistente.")
    if row["situacao"] != "ABERTO":
        raise HTTPException(409, "O pedido já foi encerrado.")


def detalhe(db, ident):
    pedido = buscar(db, "pedidos", ident)
    itens = execute(db, "SELECT produto_id, quantidade, preco_unitario_centavos FROM itens "
                       "WHERE pedido_id=%s ORDER BY produto_id", (ident,))
    pedido["itens"] = [dict(row) for row in itens]
    pedido["total_centavos"] = sum(i["quantidade"] * i["preco_unitario_centavos"]
                                   for i in pedido["itens"])
    return pedido


def inserir_item(db, ident, item):
    produto = buscar(db, "produtos", item.produto_id)
    if produto["situacao"] != "ATIVO":
        raise HTTPException(409, "Produto inativo.")
    try:
        execute(db, "INSERT INTO itens(pedido_id,produto_id,quantidade,preco_unitario_centavos) "
                    "VALUES (%s,%s,%s,%s)",
                (ident, item.produto_id, item.quantidade, produto["preco_centavos"]))
    except IntegrityError as exc:
        if exc.args[0] == 1062:
            raise HTTPException(409, "Produto já incluído no pedido.") from exc
        raise


@app.post("/clientes", status_code=201)
def criar_cliente(cliente: Cliente):
    with transaction() as db:
        ident = execute(db, "INSERT INTO clientes(nome) VALUES (%s)", (cliente.nome,)).lastrowid
        return buscar(db, "clientes", ident)


@app.post("/produtos", status_code=201)
def criar_produto(produto: Produto):
    with transaction() as db:
        ident = execute(db, "INSERT INTO produtos(nome,preco_centavos,estoque,situacao) "
                           "VALUES (%(nome)s,%(preco_centavos)s,%(estoque)s,%(situacao)s)",
                           produto.model_dump()).lastrowid
        return buscar(db, "produtos", ident)


@app.get("/produtos/{produto_id}")
def consultar_produto(produto_id: Id):
    with transaction() as db:
        return buscar(db, "produtos", produto_id)


@app.patch("/produtos/{produto_id}")
def alterar_produto(produto_id: Id, dados: Alteracao):
    campos = dados.model_dump(exclude_unset=True)
    atribuicoes = ", ".join(f"{campo}=%({campo})s" for campo in campos)
    with transaction() as db:
        execute(db, f"UPDATE produtos SET {atribuicoes} WHERE id=%(id)s", dict(campos, id=produto_id))
        return buscar(db, "produtos", produto_id)


@app.post("/pedidos", status_code=201)
def criar_pedido(pedido: Pedido):
    with transaction() as db:
        buscar(db, "clientes", pedido.cliente_id)
        ident = execute(db, "INSERT INTO pedidos(cliente_id) VALUES (%s)", (pedido.cliente_id,)).lastrowid
        for item in sorted(pedido.itens, key=lambda i: i.produto_id):
            inserir_item(db, ident, item)
        return detalhe(db, ident)


@app.post("/pedidos/{pedido_id}/itens", status_code=201)
def adicionar(pedido_id: Id, item: Item):
    with transaction() as db:
        aberto(db, pedido_id)
        inserir_item(db, pedido_id, item)
        return detalhe(db, pedido_id)


@app.delete("/pedidos/{pedido_id}/itens/{produto_id}")
def remover(pedido_id: Id, produto_id: Id):
    with transaction() as db:
        aberto(db, pedido_id)
        result = execute(db, "DELETE FROM itens WHERE pedido_id=%s AND produto_id=%s", (pedido_id, produto_id))
        if not result.rowcount:
            raise HTTPException(404, "Item inexistente.")
        pedido = detalhe(db, pedido_id)
        if not pedido["itens"]:
            raise HTTPException(409, "O pedido precisa ter pelo menos um item.")
        return pedido


def utc(data):
    return data.astimezone(timezone.utc).isoformat(timespec="microseconds")


@app.post("/pedidos/{pedido_id}/confirmar")
def confirmar(pedido_id: Id):
    with transaction() as db:
        aberto(db, pedido_id)
        for item in execute(db, "SELECT * FROM itens WHERE pedido_id=%s ORDER BY produto_id", (pedido_id,)).fetchall():
            result = execute(db, "UPDATE produtos SET estoque=estoque-%(quantidade)s "
                                "WHERE id=%(produto_id)s AND situacao='ATIVO' AND estoque>=%(quantidade)s", dict(item))
            if not result.rowcount:
                raise HTTPException(409, f"Produto {item['produto_id']} inativo ou com estoque insuficiente.")
        execute(db, "UPDATE pedidos SET situacao='CONFIRMADO', confirmado_em=%s WHERE id=%s",
                   (utc(datetime.now(timezone.utc)), pedido_id))
        return detalhe(db, pedido_id)


@app.post("/pedidos/{pedido_id}/cancelar")
def cancelar(pedido_id: Id):
    with transaction() as db:
        aberto(db, pedido_id)
        execute(db, "UPDATE pedidos SET situacao='CANCELADO' WHERE id=%s", (pedido_id,))
        return detalhe(db, pedido_id)


@app.get("/pedidos/{pedido_id}")
def consultar(pedido_id: Id):
    with transaction() as db:
        return detalhe(db, pedido_id)


@app.get("/pedidos/{pedido_id}/total")
def total(pedido_id: Id):
    with transaction() as db:
        return {"total_centavos": detalhe(db, pedido_id)["total_centavos"]}


@app.get("/clientes/{cliente_id}/pedidos")
def listar(cliente_id: Id):
    with transaction() as db:
        buscar(db, "clientes", cliente_id)
        return [detalhe(db, row["id"]) for row in execute(db,
            "SELECT id FROM pedidos WHERE cliente_id=%s ORDER BY id", (cliente_id,)).fetchall()]


@app.get("/relatorios/quantidades-vendidas")
def vendas():
    with transaction() as db:
        return [dict(row) for row in execute(db, """
            SELECT p.id AS produto_id, p.nome, COALESCE(v.quantidade,0) AS quantidade_vendida
            FROM produtos p LEFT JOIN (
                SELECT produto_id, SUM(quantidade) AS quantidade FROM itens
                JOIN pedidos ON pedidos.id=pedido_id WHERE situacao='CONFIRMADO' GROUP BY produto_id
            ) v ON p.id=v.produto_id ORDER BY p.id
        """)]


@app.get("/relatorios/nunca-vendidos")
def nunca_vendidos():
    with transaction() as db:
        return [dict(row) for row in execute(db, """
            SELECT p.* FROM produtos p WHERE NOT EXISTS (
                SELECT 1 FROM itens i JOIN pedidos o ON o.id=i.pedido_id
                WHERE i.produto_id=p.id AND o.situacao='CONFIRMADO'
            ) ORDER BY p.id
        """)]


@app.get("/relatorios/total-confirmado")
def faturamento(inicio: AwareDatetime, fim: AwareDatetime):
    if inicio >= fim:
        raise HTTPException(422, "O início deve anteceder o fim.")
    with transaction() as db:
        itens = execute(db, "SELECT quantidade, preco_unitario_centavos FROM itens "
                           "JOIN pedidos ON pedidos.id=pedido_id WHERE situacao='CONFIRMADO' "
                           "AND confirmado_em>=%s AND confirmado_em<%s", (utc(inicio), utc(fim)))
        return {"total_centavos": sum(i["quantidade"] * i["preco_unitario_centavos"] for i in itens)}


@app.get("/produtos")
def listar_produtos():
    with transaction() as db:
        return [dict(produto) for produto in execute(db, "SELECT * FROM produtos ORDER BY id")]
