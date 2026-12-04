# TechBox · Modelagem e persistência

Dois clientes podem abrir pedidos para a última unidade de um produto. A abertura registra a quantidade desejada e o preço oferecido. A confirmação consome o saldo. Essa diferença determina onde guardar o preço, quando alterar o estoque e como decidir qual compra poderá ser concluída.

## Diagrama entidade-relacionamento

```mermaid
erDiagram
    CLIENTE ||..o{ PEDIDO : realiza
    PEDIDO ||--|{ ITEM : contem
    PRODUTO ||--o{ ITEM : identifica
```

| Relacionamento | Cardinalidades e motivo |
| --- | --- |
| Cliente realiza pedido | Um cliente recém-cadastrado pode ter **zero ou muitos pedidos**. Cada pedido pertence a **exatamente um cliente**. |
| Pedido contém item | Um pedido registrado pela API contém **um ou muitos itens**. Cada item pertence a **exatamente um pedido**. |
| Item identifica produto | Cada item referencia **exatamente um produto**. Um produto pode aparecer em **zero ou muitos itens** ao longo de várias compras, inclusive permanecer no catálogo sem venda. |

**Item** resolve a relação muitos-para-muitos entre pedido e produto. A quantidade adquirida e o preço praticado dependem dos dois juntos. Por exemplo, um mouse pode constar com duas unidades a R$ 49,90 em um pedido e com uma unidade a R$ 59,90 em outro.

## Modelo relacional

| Relação | Atributos | Chave primária (PK) | Chaves estrangeiras (FK) |
| --- | --- | --- | --- |
| clientes | id, nome | id | — |
| produtos | id, nome, preco_centavos, estoque, situacao | id | — |
| pedidos | id, cliente_id, situacao, confirmado_em | id | cliente_id → clientes.id |
| itens | pedido_id, produto_id, quantidade, preco_unitario_centavos | (pedido_id, produto_id) | pedido_id → pedidos.id e produto_id → produtos.id |

## Estrutura física e integridade

As quatro tabelas usam InnoDB. Todos os campos são obrigatórios, exceto `confirmado_em`. Os IDs de cliente, produto e pedido são inteiros com `AUTO_INCREMENT`. Um cliente pode ter o mesmo nome que outro e um produto pode ser renomeado. O ID permite distinguir esses registros e manter os vínculos após uma alteração. [Script SQL de criação](../db/01-schema.sql)

| Campo | Decisão e regra representada |
| --- | --- |
| clientes.nome | `VARCHAR(200)` guarda o nome usado para identificar o comprador na consulta. A API remove espaços nas extremidades e exige pelo menos um caractere. |
| produtos.nome | `VARCHAR(200)` descreve o artigo comercializado. O nome fica no catálogo, evitando repeti-lo em cada compra. |
| produtos.preco_centavos | `INT` com `CHECK (preco_centavos >= 0)`. R$ 49,90 são armazenados como 4990, permitindo aritmética exata em centavos. |
| produtos.estoque | `INT` registra unidades discretas. Zero representa um produto esgotado. O `CHECK` rejeita valores negativos. |
| produtos.situacao | `ENUM('ATIVO','INATIVO')` permite suspender vendas de um produto preservando suas referências históricas. A API assume ATIVO no cadastro quando o campo é omitido. |
| pedidos.cliente_id | A FK obrigatória exige um comprador existente e preserva o vínculo entre o cliente e todas as suas compras. |
| pedidos.situacao | `ENUM('ABERTO','CONFIRMADO','CANCELADO')` distingue intenção de compra, venda efetivada e desistência. O banco inicia o pedido como ABERTO. |
| pedidos.confirmado_em | `CHAR(32)` ASCII registra o instante da venda. A API padroniza o texto em UTC com seis casas de microssegundos, permitindo ordenar e filtrar cronologicamente. O `CHECK` exige valor presente exatamente nos pedidos confirmados. A validação do formato depende da aplicação. |
| itens.pedido_id e itens.produto_id | As FKs impedem itens órfãos. A PK composta garante a unicidade do par. Duas unidades do mesmo produto são registradas numa linha de quantidade 2. Inserir novamente o mesmo par viola a PK. |
| itens.quantidade | `INT` com `CHECK (quantidade > 0)`. Um item com zero unidades não representa uma aquisição. |
| itens.preco_unitario_centavos | `INT` com limite inferior zero. Ao incluir o item, a API copia o preço vigente do catálogo. Alterar o preço do produto depois preserva o valor histórico da compra. |

As FKs também impedem excluir um registro que ainda possua dependentes. A exclusão prevista no case remove apenas o item de um pedido aberto. A PK composta localiza a linha pelo par pedido e produto.

## Operações, transações e concorrência

| Operação | Comportamento que preserva a regra |
| --- | --- |
| Abrir pedido | A API exige pelo menos um item e insere o cabeçalho e os itens na mesma transação. Um produto inexistente, inativo ou repetido desfaz toda a criação. |
| Incluir ou remover item | A API bloqueia a linha do pedido com `SELECT ... FOR UPDATE` e verifica o estado ABERTO. Se a remoção deixar o pedido vazio, executa rollback. A cardinalidade mínima de um item depende dessa transação, pois a FK valida apenas a existência do pai de cada item. |
| Confirmar | Com a linha do pedido bloqueada, a API percorre os produtos por ID crescente e tenta baixar cada saldo. Só após todas as baixas registra CONFIRMADO e o instante da confirmação. Um único commit torna a venda persistente. |
| Cancelar ou repetir a confirmação | A operação também exige estado ABERTO sob bloqueio. O cancelamento preserva o saldo porque o pedido aberto ainda não consumiu estoque. Uma nova confirmação de pedido encerrado retorna HTTP 409. |

A baixa usa a seguinte condição no próprio comando SQL (aqui, `?` representa um parâmetro):

```sql
UPDATE produtos
SET estoque = estoque - ?
WHERE id = ? AND situacao = 'ATIVO' AND estoque >= ?;
```

**Exemplo com uma unidade e dois pedidos.** A primeira transação a atualizar o produto bloqueia sua linha. Se ela confirmar a venda, a segunda encontrará saldo zero. Seu UPDATE afetará zero linhas e a API devolverá **409**. Se outros produtos do segundo pedido já tiveram baixa, o rollback restaurará esses saldos. Se duas requisições tentarem confirmar **o mesmo pedido**, o bloqueio do cabeçalho faz a segunda verificar o estado já atualizado. Processar os produtos em ordem comum reduz o risco de bloqueios circulares.

O DDL protege domínios, limites, referências e unicidade mesmo em operações SQL diretas. As transições autorizadas, a exigência de item ativo e a sincronização entre baixa e confirmação são regras do fluxo transacional da API. Uma atualização manual do pedido por SQL pode contornar esse fluxo. [Implementação das operações](../app.py) · [Commit e rollback](../db.py)

## Consultas e índices

| Pergunta | Implementação e custo |
| --- | --- |
| Quanto vale o pedido? | Recupera os itens pelo prefixo `pedido_id` da PK composta. A API soma `quantidade × preco_unitario_centavos`. Calcular o total evita manter outro campo sincronizado após cada alteração de item. |
| Quais são os pedidos do cliente? | Filtra pela FK indexada `pedidos.cliente_id`. A listagem atual carrega o detalhe de cada pedido encontrado, por isso o número de consultas cresce com a quantidade de pedidos do cliente. |
| Quantas unidades de cada produto foram vendidas? | Junta itens e pedidos confirmados, agrupa por produto e soma quantidades. O `LEFT JOIN` com o catálogo e o `COALESCE` incluem produtos com zero vendas. |
| Quanto foi confirmado no período? | O índice explícito sobre `confirmado_em` permite buscar por intervalo. A SQL filtra e junta os itens e a API soma os valores históricos. O início é inclusivo e o fim exclusivo, para que períodos consecutivos não contem duas vezes a mesma venda. |
| Quais produtos nunca participaram de uma venda confirmada? | `NOT EXISTS` procura uma ocorrência do produto ligada a um pedido confirmado. O índice da FK `itens.produto_id` permite localizar seus itens. Participar apenas de pedidos abertos ou cancelados mantém o produto no resultado. |

## Execução e demonstração

Na raiz do repositório, execute `docker compose up` e abra http://localhost:8000/docs. Na primeira inicialização de um volume vazio, a imagem MySQL cria o banco, executa o DDL e carrega os seis produtos pelo INSERT do catálogo. Inicializações seguintes reutilizam os dados. [Instruções de execução](../README.md) · [Carga inicial](../db/02-catalogo.sql)

Importe a [collection do Insomnia](../insomnia/TechBox.json) e execute desde a primeira requisição. Os cadastros iniciais fornecem os IDs para os passos seguintes.

| Passos | Evidência esperada |
| --- | --- |
| 06 a 12 | Dois mouses entram no pedido a R$ 49,90 cada. O preço atual muda para R$ 59,90, um cabo é adicionado e removido e a compra é confirmada. O total histórico continua em **9980 centavos**. |
| 13 a 18 | Um segundo pedido é cancelado. Ele aparece na listagem da cliente. Os relatórios de vendas consideram somente os pedidos confirmados. |
| 19 a 22 | A falta de estoque no cabo impede confirmar todo o pedido. A API devolve **409**, o pedido permanece **ABERTO** e o mouse conserva as **3 unidades** anteriores à tentativa. |
