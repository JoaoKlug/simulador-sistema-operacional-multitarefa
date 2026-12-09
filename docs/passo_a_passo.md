# Guia Passo a Passo: Telas, Elementos Visuais e Arquitetura do Simulador de S.O.

Disciplina: Sistemas Operacionais e Sistemas de Tempo Real  
Autor Original da Especificação: Prof. Dr. Marco Aurélio Wehrmeister  
Referência Teórica Fundamental: Prof. Dr. Carlos Alberto Maziero (*Sistemas Operacionais: Conceitos e Mecanismos*)  
Implementação: Simulador de Sistema Operacional Multitarefa Preemptivo com *Time-Travel* (Python 3.12 / CustomTkinter)

---

## 1. Visão Geral e Arquitetura em Camadas

O software desenvolvido é uma ferramenta de simulação visual e interativa cujo objetivo principal é tornar visíveis os mecanismos internos que governam a execução de processos em computadores modernos. Em sistemas operacionais reais, fenômenos cruciais como preempção, troca de contexto, filas de espera e disputas por processadores acontecem em frações microscópicas de segundo dentro do chip de silício. Este simulador materializa esses conceitos teóricos em um ambiente gráfico onde o tempo flui em pulsos discretos chamados de ticks, permitindo que estudantes e pesquisadores avancem, retrocedam e analisem detalhadamente cada decisão tomada pelo núcleo.

Para alcançar total fidelidade teórica e alta qualidade de engenharia de software, o sistema foi construído sobre uma arquitetura estritamente desacoplada em quatro camadas orientadas a objetos. A camada visual, localizada no pacote *gui*, opera sob o padrão Passive View, o que significa que a interface é completamente passiva e não calcula regras de negócio; ela apenas desenha na tela o que recebe e repassa as interações do usuário. Logo abaixo, a camada de apresentação, no pacote *controlador*, faz o papel de mediadora convertendo os dados internos do sistema em estruturas imutáveis de transferência chamadas DTOs. A camada de simulação, contida no pacote *simulador*, orquestra o motor de execução, a leitura de arquivos e o gerenciamento de estados passados e futuros. Por fim, a camada central, no pacote *core*, implementa as regras rigorosas do hardware simulado, dos processadores, das interrupções de relógio e do núcleo monolítico do sistema operacional.

---

## 2. Tela Principal do Simulador

A tela principal representa a estação de trabalho do usuário. Nela convergem todos os comandos de controle temporal, o resumo dos parâmetros da máquina simulada, a representação gráfica do histórico de execução e a inspeção detalhada de cada processo ativo no sistema.

![Tela Principal do Simulador](prints/principal.png)

### Os Botões de Ação e o Controle do Tempo

A jornada de uso tem início na faixa horizontal posicionada no canto superior esquerdo da interface, onde estão agrupados os controles de fluxo da simulação. O primeiro componente dessa sequência é o botão Carregar Arquivo. Ao clicar neste botão, a interface invoca a classe *LeitorConfiguracao*, pertencente à camada de simulação, que analisa sintaticamente um arquivo texto com as definições das tarefas e instancia um novo objeto da classe *SistemaOperacional*, reiniciando o relógio global no tick zero e renovando todos os dados em tela.

Logo ao lado, os botões Avançar Tick e Retroceder formam o coração do mecanismo de exploração passo a passo com viagem no tempo. Cada clique em Avançar Tick comanda a classe *Hardware* a disparar um pulso de temporizador físico por meio do método *gerar_interrupcao_tick*. Esse pulso gera uma interrupção de hardware conhecida como IRQ 0, capturada e tratada pelo tratador de interrupções do *Kernel*. Como resposta, o núcleo executa um ciclo de instruções em cada CPU física disponível, recalcula prioridades com o escalonador e despacha as tarefas vencedoras. O botão Retroceder, por sua vez, realiza a operação inversa: a classe *Simulador* consulta o *GerenciadorHistorico* e, enquanto houver passos anteriores salvos na pilha de memória, desempilha o último estado e restaura instantaneamente o sistema operacional ao tick exato anterior, sem perda de consistência. O botão Retroceder fica habilitado apenas quando existem snapshots prévios, voltando a ficar desabilitado caso o usuário retorne ao tick zero.

Para experimentos que envolvem cenários longos, o botão Execução Completa aciona o método *executar_completo* da classe *Simulador*, disparando internamente um laço contínuo de avanço de ticks que grava todo o histórico passo a passo até que todas as tarefas completem os dez ciclos periódicos regulamentares do projeto, atualizando a tela de uma só vez com o resultado final da execução. Quando o usuário deseja documentar ou compartilhar o resultado visual, o botão Exportar Imagem delega à classe *DesenhistaGantt* a leitura da coleção de todos os estados históricos reunidos pelo *Simulador* e renderiza um arquivo de imagem completo em alta resolução nos formatos PNG ou JPG através da biblioteca Pillow. Por fim, o botão Abrir Log aciona utilitários do módulo *core/logger.py* e executa diretamente o Bloco de Notas do sistema operacional hospedeiro, permitindo ao usuário examinar o arquivo de texto pedagógico *log_so.txt*, onde cada decisão de despacho, preempção, desempate e ciclo computacional do núcleo foi descrita em linguagem detalhada.

### O Painel de Parâmetros Globais do Sistema Operacional

No lado oposto da barra superior, acomodado dentro de um quadro de cantos arredondados, repousa o painel informativo com as configurações ativas da máquina simulada. Esse componente funciona como um espelho de leitura em tempo real das propriedades estruturais do sistema operacional.

A primeira linha do painel apresenta o valor do Tick Atual e o nome do Escalonador em atividade. O tick decorrente representa o relógio global discreto do hardware, obtido a partir do atributo *tick_atual* da classe *Hardware* e exposto pela propriedade correspondente na classe *SistemaOperacional*. Essa contagem avança a cada pulso de interrupção, retrocede durante a viagem no tempo e reinicia em zero ao carregar novos arquivos. Logo ao lado, a indicação do escalonador traduz o atributo *algoritmo* armazenado na classe *Kernel*, informando ao operador se a fila de prontos está sendo organizada sob a política de prioridade fixa por período Rate Monotonic ou sob a política de prioridade dinâmica pelo menor prazo absoluto Earliest Deadline First.

A segunda linha do painel informa a quantidade de Processadores e o valor do Quantum. A contagem de processadores reflete o tamanho da lista de processadores físicos *Hardware.cpus*, informando quantas tarefas podem ser executadas simultaneamente em uma arquitetura de multiprocessamento simétrico. O quantum reflete o atributo *quantum_global* mantido na classe *SistemaOperacional*, determinando a fatia máxima de tempo contínuo que uma tarefa pode usufruir de uma CPU antes de sofrer preempção por tempo compartilhado. Posicionado na lateral direita deste painel, um pequeno botão com ícone de lápis dá acesso instantâneo ao diálogo de configuração global, permitindo alterar essas variáveis a qualquer momento da execução.

### O Gráfico de Gantt e a Linha do Tempo

Ocupando toda a área central da janela, o Gráfico de Gantt constitui o elemento mais rico e didático do simulador, traduzindo o histórico temporal de todos os estados registrados na classe *GerenciadorHistorico* em um desenho límpido sobre a tela do aplicativo. Sua concepção visual adota rigorosamente a convenção do livro do professor Carlos Maziero: as tarefas são distribuídas ao longo do eixo vertical de baixo para cima, dispostas em ordem decrescente de identificador, de modo que a Tarefa 1 se posicione diretamente adjacente ao eixo horizontal do tempo. Essa ordenação decrescente é estabelecida pelo controlador a partir da lista de tarefas fornecida por *SistemaOperacional.tarefas*, originada na lista de blocos de controle de tarefas mantida por *Kernel.gerenciador_tarefas.tcbs*.

Ao longo do eixo horizontal, o tempo é subdividido em colunas verticais correspondentes a cada tick de relógio. Quando uma tarefa é selecionada pelo escalonador e despachada para uma CPU física através da classe *Despachante*, o intervalo percorrido por aquela CPU é registrado no atributo de histórico da tarefa. Na tela, esse intervalo é desenhado como um bloco retangular sólido preenchido com a cor de identificação da tarefa, definida em código hexadecimal no seu bloco de controle, contendo no seu centro o texto identificador do processador físico alocado, como C1 ou C2. Por outro lado, caso a tarefa tenha chegado ao sistema e esteja pronta para computar, mas todas as CPUs estejam ocupadas por tarefas de prioridade superior, o gráfico desenha um bloco inteiramente branco e vazado, evidenciando de forma imediata o tempo que o processo passou retido na fila de espera. Se a tarefa tiver sido colocada manualmente em suspensão pelo usuário, o intervalo correspondente recebe um preenchimento pontilhado característico.

Abaixo da régua horizontal de tempo, localiza-se a faixa exclusiva denominada CPU OFF. Em consonância com os requisitos de projeto e a teoria de sistemas operacionais, o escalonador prioriza a economia de recursos desligando os processadores físicos sempre que não houver tarefas prontas aguardando na fila. Cada intervalo em que um processador permaneceu ocioso é demarcado nessa faixa através de colchetes horizontais discretos rotulados com o identificador do núcleo desligado. Logo abaixo, a legenda integrada do gráfico exibe o acumulador textual de ociosidade, calculando a soma exata de tempo em que cada processador esteve sem carga através do atributo *tempo_desligado* da classe *CPU*.

Para além dos blocos de estado contínuo, o Gráfico de Gantt pontua momentos singulares do ciclo de vida das tarefas por meio de marcadores geométricos de eventos instantâneos, gerados a cada pulso de relógio pelo método de conclusão de intervalo da classe *GerenciadorTarefas*. Uma seta vertical verde apontando para baixo indica o instante exato em que a tarefa ingressa no sistema ou tem seu período reativado para um novo ciclo de execução. Uma seta vertical azul apontando para cima assinala o momento preciso em que a tarefa conclui sua cota de duração computacional e encerra sua atividade no ciclo corrente. Quando uma tarefa não consegue finalizar sua computação antes do esgotamento do seu prazo limite, o sistema detecta o atraso através do atributo booleano *sofreu_atraso* da classe *TCB* e desenha um triângulo vermelho com ponto de exclamação, acompanhado de uma borda destacada em torno do bloco. Por fim, caso duas tarefas empatem em todos os critérios formais de prioridade, prazo, ingresso e duração, forçando o escalonador a recorrer a um sorteio determinístico em *Escalonador._desempatar*, um pequeno losango dourado é desenhado no instante em que a tarefa sorteada é despachada para a CPU.

### A Barra Inferior e os Cartões de Controle de Tarefas

Na base da tela estende-se uma barra horizontal rolável que expõe o estado dinâmico de cada tarefa individual cadastrada no sistema. Cada cartão retangular corresponde a uma instância viva da classe *TCB*, sigla em inglês para Task Control Block ou Bloco de Controle de Tarefa, definida no arquivo *core/kernel/tcb.py*. Essa estrutura de dados unificada é mantida pelo gerenciador de tarefas do núcleo e acessada publicamente pela propriedade *SistemaOperacional.tarefas*.

Na extremidade esquerda da barra, um botão destacado com o símbolo de adição oferece um atalho para que o operador introduza uma nova tarefa no sistema em qualquer estágio da simulação. Ao lado, enfileiram-se os cartões de controle individuais. Cada cartão apresenta no seu topo um pequeno quadrado colorido que sintetiza a identidade cromática do processo, acompanhado de um título composto pelo nome da tarefa e pela CPU onde ela se encontra alocada no tick corrente, como Tarefa 3 operando na CPU 1. Essa associação direta entre processo e processador é realizada pelo despachante do núcleo no ato da restauração de contexto. No canto superior direito do cartão, um botão em miniatura com o ícone de lápis abre o diálogo de edição individual daquela tarefa.

No corpo do cartão, linhas de dados técnicos relatam a situação da tarefa com precisão matemática. A primeira linha descreve o Estado atual do processo, correspondendo à enumeração *EstadoTarefa* gerenciada pelo núcleo. Uma particularidade pedagógica essencial reside no fato de que, quando uma tarefa periódica conclui sua duração e passa a aguardar o início do seu próximo ciclo, o cartão não exibe apenas o texto de espera, mas calcula e apresenta o tick exato do próximo disparo periódico, como AGUARDANDO T100, obtido através do método *obter_proximo_inicio* da própria classe *TCB*.

As linhas seguintes descrevem a evolução computacional da tarefa. O campo Execução exibe a razão entre o tempo de CPU já consumido e a duração total estipulada para cada ciclo, valor incrementado a cada ciclo de instrução executado pela classe *CPU*. O campo Ciclos informa quantas execuções periódicas completas a tarefa já realizou rumo ao teto regulamentar de dez ciclos estabelecido pela especificação, momento após o qual a tarefa assume o estado definitivo de finalizada. Os campos de Ingresso, Período e DeadLine Relativo expõem os parâmetros cronológicos fixados para a tarefa, enquanto o DeadLine Absoluto exibe o tick exato em que o ciclo atual atingirá seu prazo fatal. Caso o relógio ultrapasse esse deadline sem que a computação tenha sido concluída, a borda do cartão tem sua espessura duplicada para alertar o usuário sobre a perda do prazo de tempo real. Na extremidade inferior da barra, uma faixa discreta de rodapé apresenta uma legenda com os atalhos de adição e edição e a codificação das bordas e cores de estado.

---

## 3. Modal de Configuração do Sistema Operacional

O diálogo de configuração do sistema operacional permite ao operador realizar intervenções globais sobre a arquitetura da máquina simulada em pleno tempo de execução, cumprindo os requisitos de experimentação interativa do projeto.

![Modal de Configuração do Sistema Operacional](prints/edicaoSO.png)

### Elementos Visuais e Mapeamento com o Núcleo

Ao ser acionado a partir do botão com ícone de lápis localizado na barra superior da janela principal, o diálogo modal consulta o controlador e pré-carrega os parâmetros vigentes da classe *SistemaOperacional*. A interface apresenta três campos de entrada estruturados de forma clara e acessível, finalizados por um botão de confirmação.

O primeiro campo consiste em uma caixa de seleção intitulada Escalonador, que permite ao usuário alternar a política de escalonamento do núcleo entre Rate Monotonic e Earliest Deadline First. Quando uma nova política é selecionada e salva, a chamada chega ao método *modificar_parametros_sistema* da classe *SistemaOperacional*, que por sua vez aciona *Kernel.alterar_algoritmo*. O núcleo descarta o escalonador antigo e instancia uma nova estratégia a partir da fábrica *criar_escalonador*, reclassificando de imediato a prioridade de todas as tarefas aptas que aguardam na fila de prontos.

O segundo campo é uma caixa de texto numérica denominada Quantum. Esse parâmetro define a fatia máxima de tempo contínuo permitida para a execução de um processo antes que ocorra a preempção por tempo compartilhado. O valor digitado é validado pelo sistema operacional para assegurar que não sejam aceitos números negativos, sendo gravado diretamente no atributo *quantum_global* da classe *SistemaOperacional*.

O terceiro campo é a caixa de texto intitulada Processadores, destinada a configurar a capacidade de paralelismo simétrico do hardware simulado. O valor informado representa a quantidade total de núcleos de processamento simultâneos da máquina, governando o redimensionamento do vetor de CPUs na classe *Hardware*. O método *SistemaOperacional._redimensionar_cpus* valida se a quantidade informada é de pelo menos um processador. Caso o usuário aumente o número de CPUs, novas instâncias da classe *CPU* são criadas e anexadas ao hardware. Caso a quantidade seja reduzida, o despachante é convocado para salvar com segurança o contexto de quaisquer tarefas que estivessem rodando nos processadores excedentes antes de sua remoção, evitando qualquer corrupção de estado.

### Ciclo de Validação e Eventos Disparados

A confirmação dos novos parâmetros ocorre pelo clique no botão Salvar Configuração. Esse clique dispara uma sequência orquestrada de eventos no núcleo e no motor de simulação. Em primeiro lugar, a classe *Simulador* captura uma cópia integral do estado atual do sistema operacional e a armazena na pilha de memória da classe *GerenciadorHistorico*. Essa salvaguarda garante que qualquer reconfiguração global possa ser revertida caso o operador deseje retroceder no tempo.

Em seguida, o método de modificação da classe *SistemaOperacional* realiza a validação semântica de todos os campos. Se qualquer parâmetro for inválido, como uma quantidade nula de processadores ou um valor não numérico, o sistema rejeita a operação e exibe uma caixa de mensagem nativa detalhando o erro sem alterar a simulação. Se os dados forem válidos, o núcleo executa o método *Kernel.reescalonar_estado_atual*, reorganizando a alocação de tarefas entre as CPUs com base na nova configuração. Por fim, o controlador notifica a janela principal, que executa o método *atualizar_interface* e redesenha o cabeçalho, os cartões de tarefas e o Gráfico de Gantt no mesmo instante de relógio.

---

## 4. Modal de Edição de Tarefas

O diálogo de edição de tarefas possibilita a inspeção e a alteração cirúrgica dos atributos estáticos e dinâmicos de qualquer processo individual presente no sistema operacional, permitindo simular falhas, antecipações e anomalias de execução em tempo real.

![Modal de Edição de Tarefas](prints/edicaoTarefa.png)

### Elementos Visuais e Parâmetros do Processo

Ao clicar no botão de lápis contido no cartão de uma tarefa na barra inferior, a janela abre este diálogo preenchendo todos os seus campos com as informações exatas contidas na instância correspondente da classe *TCB*. O formulário é organizado verticalmente em sete entradas de dados, concluídas por um botão de ação.

A primeira entrada é a caixa de seleção Estado, que permite transitar manualmente a condição operacional da tarefa entre as opções NOVA, PRONTA, EXECUTANDO, SUSPENSA, AGUARDANDO e FINALIZADA. Essa escolha manipula diretamente a propriedade *estado* do bloco de controle da tarefa, regida pela enumeração *EstadoTarefa*.

O segundo campo é a entrada Cor Hexadecimal, onde o usuário pode alterar a cor de identificação visual da tarefa inserindo um código padrão de seis caracteres, como 0000FF para azul puro. Essa informação é gravada no atributo *cor_hex* da classe *TCB* após validação por expressão regular executada pelo sistema operacional.

Os campos seguintes definem os parâmetros temporais do processo. O campo Ingresso configura o instante de relógio em que a tarefa se torna elegível para admissão no sistema, gravado em *TCB.instante_ingresso*. O campo Duração especifica quantos ticks de processamento de CPU são necessários para concluir um ciclo de trabalho, registrado em *TCB.duracao*. O campo Período define o intervalo regular de reativação periódica da tarefa, alimentando o atributo *TCB.periodo*. O campo DeadLine Relativo estipula o prazo máximo concedido à tarefa para concluir sua computação a partir do instante em que cada ciclo se inicia, armazenado em *TCB.prazo_relativo*. Por fim, o campo Execução Atual permite ao operador alterar o progresso computacional acumulado pelo processo no ciclo ativo, ajustando o atributo *TCB.tempo_ja_executado*.

### Validação Semântica Estrita e Reações do Sistema

O botão Salvar Alterações submete o formulário à avaliação rigorosa do método *modificar_tarefa* da classe *SistemaOperacional*. Para preservar a coerência teórica da simulação, o sistema não aceita modificações semanticamente inconsistentes. O sistema operacional rejeita terminantemente tentativas de colocar uma tarefa nos estados de pronta ou executando se o relógio atual ainda não alcançou o seu instante de ingresso. Da mesma forma, uma tarefa que já completou ciclos periódicos ou cujo relógio já superou o instante de entrada não pode ser revertida para o estado inicial de nova. É igualmente proibido manter uma tarefa em execução se o valor informado para execução atual for maior ou igual à sua duração, situação em que a tarefa deveria transitar para aguardando. Além disso, o sistema impede a atribuição de período nulo, pois períodos iguais a zero caracterizam tarefas aperiódicas, que estão fora do escopo desta versão do simulador.

Quando as alterações são aprovadas pelas regras semânticas, a classe *Simulador* salva previamente o estado anterior no *GerenciadorHistorico* para viabilizar retrocessos futuros. Em seguida, o método *SistemaOperacional._realocar_cpu_apos_edicao* verifica se a tarefa foi transferida para um estado inativo, como suspensa, aguardando ou finalizada; nesses casos, a CPU física onde ela porventura executava é imediatamente desocupada. Logo após, o núcleo invoca o método de reescalonamento para permitir que o escalonador eleja outro processo pronto para a CPU liberada. O prazo absoluto da tarefa é recalculado somando o tick de início do ciclo ao novo prazo relativo sem quebrar a simulação, e a interface gráfica atualiza instantaneamente o cartão da tarefa e o Gráfico de Gantt.

---

## 5. Conclusão Integrada

A estrutura visual e funcional do simulador reflete com rigor os conceitos consagrados na literatura clássica de sistemas operacionais. A total separação entre a apresentação passiva e a inteligência do núcleo assegura que nenhum dado exibido na tela seja artificial ou desconectado das estruturas internas do sistema. Cada linha, cor e número apresentado nas janelas e modais descritos neste documento possui rastreabilidade direta para as classes de hardware, processadores, blocos de controle de tarefas e despachantes do núcleo, proporcionando uma experiência de aprendizado consistente, transparente e cientificamente embasada.
