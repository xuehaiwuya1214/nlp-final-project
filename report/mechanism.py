"""Scientific illustrations tied to the first formal episode and the material graph."""
from art import Art, cameo, paper, boot, lock, clock, INK, MUTED, LINE, SKY, BLUE, RUST, GOLD, SAND, TEAL, GREEN, GRAY, PALE


def interaction():
    a = Art(446, "书房中的取样请求、角色应答与状态更新")
    for x, text in [(12, "角色智能体"), (332, "话轮协调"), (624, "世界引擎")]:
        a.text(x,25,text,21,INK,bold=True)
    a.text(133,25,"各自决定",17,MUTED)
    a.text(436,25,"按点名规则",17,MUTED)
    a.text(731,25,"检查并执行",17,MUTED)
    a.line(12,39,888,39,LINE,1.4)
    for y,role,person,action,color in [(86,"holmes","福尔摩斯","希望还原纸条的位置",BLUE),
                                        (180,"soames","苏姆斯","决定配合当面展示",TEAL)]:
        cameo(a,53,y,role)
        a.text(102,y-5,person,20,color,bold=True)
        a.text(102,y+23,action,17,MUTED)
    a.arrow(273,86,334,86,BLUE)
    a.arrow(334,164,271,164,TEAL)
    a.path("M346 64 H555 V108 H401 L383 122 V108 H346Z", BLUE,1.9,SKY)
    a.center(450,93,"点名苏姆斯",19,BLUE,bold=True)
    a.path("M384 137 H554 V181 H354 V137 H370 V122Z",TEAL,1.9,GREEN)
    a.center(454,166,"优先交给被问者",18,TEAL,bold=True)
    a.center(455,212,"开放话轮再选其他听众",17,MUTED)
    a.path("M268 191 V232 H595 V129 H632", TEAL,2.3)
    a.head(632,129,0,TEAL)
    paper(a,642,70,.92)
    lock(a,731,112,True)
    a.text(777,87,"同处书房",18,INK,bold=True)
    a.text(777,115,"本人同意",18,INK,bold=True)
    a.text(777,143,"校样已锁",18,INK,bold=True)
    a.line(633,162,875,162,LINE,1.5)
    a.center(754,191,"开锁 → 出示 → 复锁",18,RUST,bold=True)
    a.center(754,217,"状态写回同一份世界记录",17,MUTED)
    a.path("M875 201 H887 V287 H861",RUST,2)
    a.head(860,287,180,RUST)
    a.rect(11,252,848,89,PALE,r=8)
    clock(a,57,296,27,6,0)
    a.arrow(114,296,820,296,LINE,3)
    for x, label, time, col in ((154,"提出请求","18:00",BLUE),(346,"口头答应","18:01",TEAL),
                                 (546,"出示三张校样","18:01",RUST),(766,"重新锁好","18:01",RUST)):
        a.center(x,279,time,17,col,latin=True,bold=True)
        a.dot(x,296,7,col,"white",2)
        a.center(x,327,label,18,col,bold=True)
    a.path("M440 343 V359 H225 V376 M440 359 H606 V376",TEAL,2.2)
    a.head(225,376,90,TEAL)
    a.line(599,376,613,376,RUST,3)
    for x,name in [(40,"holmes"),(98,"soames"),(156,"watson"),(589,"bannister")]:
        cameo(a,x,412,name,.78)
    a.text(206,405,"书房内三人各自记住亲历",19,TEAL,bold=True)
    a.text(206,432,"新记忆参与下一轮决策",17,MUTED)
    a.text(635,405,"班尼斯特在石院",19,RUST,bold=True)
    a.text(635,432,"不获得这段现场记录",17,MUTED)
    a.path("M39 382 H4 V107 H15",TEAL,2.1,dash="5 4")
    a.head(15,107,0,TEAL)
    a.save("interaction")


def evidence():
    a = Art(318,"一项比对需要来自两地的四条亲历记录")
    a.text(10,24,"(a)  原著细节与本轮查验",20,INK,bold=True)
    a.text(538,24,"(b)  保持内容不变，替换来源",20,INK,bold=True)
    a.line(10,40,890,40,LINE,1.4)
    a.line(516,51,516,309,LINE,1.5)
    a.text(18,75,"庄园",20,BLUE,bold=True)
    a.text(73,75,"亨利同意出示",17,MUTED)
    a.text(274,75,"泥沼",20,TEAL,bold=True)
    a.text(329,75,"查验遗落物",17,MUTED)
    boot(a,38,90,.94)
    boot(a,311,90,.94,True)
    for x, label, color in ((107,"左脚  ·  厂记",BLUE),(382,"右脚  ·  厂记",TEAL)):
        a.center(x,219,label,18,color,bold=True)
        a.line(x-34,229,x-34,239,color,1.6)
        a.line(x+30,229,x+30,239,color,1.6)
        a.path(f"M{x-34} 239 H{x+30}",color,1.6)
        a.path(f"M{x} 239 V253 H245",color,1.6)
    a.line(245,253,245,269,INK,2)
    a.head(245,269,90,INK,8)
    a.center(245,296,"比对两只靴子的厂记与左右脚",19,INK,bold=True)
    for x,t in zip((590,675,762,842),("左脚","左靴厂记","右脚","右靴厂记")):
        a.center(x,76,t,17,MUTED)
    for j in range(2):
        y=109+111*j
        for k,x in enumerate((590,675,762,842)):
            alt = (j==1 and k==3)
            a.dot(x,y,13,SAND if alt else GREEN,RUST if alt else TEAL,1.7)
            if alt:
                a.center(x,y+6,"引",16,RUST,bold=True)
            else:
                a.path(f"M{x-7} {y} l5 5 9 -11",TEAL,2.8)
        a.center(718,y+43,"四项均亲历，开放比对操作" if not j else "右靴厂记仅为转述，继续查证",18,TEAL if not j else RUST,bold=True)
    a.line(542,174,889,174,LINE,1.1,"5 4")
    a.center(718,300,"比对本身仍须由角色选择执行",17,MUTED)
    a.save("evidence")


def itinerary():
    a = Art(303, "第一局第 25 至 28 步的个人地图与意图执行记录")
    a.text(10,25,"(a)  第 25 步选定回书房追问身高",20,INK,bold=True)
    a.text(565,25,"(b)  每步执行后分别登记",20,INK,bold=True)
    a.line(10,41,890,41,LINE,1.3)
    a.line(541,54,541,288,LINE,1.3)
    a.path("M88 136 V91 M322 155 V221",GRAY,2,"none","5 5")
    a.line(469,136,469,91,GRAY,2)
    for x,y,label,above in [(88,83,"顶层门外",True),(322,226,"运动场",False),(469,83,"卧室",True)]:
        a.dot(x,y,7,PALE,GRAY,1.8)
        a.center(x,y-13 if above else y+29,label,17,MUTED)
    for x,label,color in [(88,"楼上第二间",BLUE),(205,"楼上第一间",TEAL),(322,"石院",TEAL),(469,"书房",RUST)]:
        a.center(x,190,label,18,color,bold=True)
        a.dot(x,145,12,"white",color,2.8)
        a.dot(x,145,6,color)
    for i,(x,y) in enumerate(((102,190),(219,307),(336,454)),25):
        a.arrow(x,145,y,145,TEAL,3)
        a.center((x+y)/2,129,f"第 {i} 步",17,TEAL,bold=True)
    cameo(a,469,237,"soames",.75)
    a.line(469,200,469,207,RUST,2)
    a.center(469,287,"追问苏姆斯",17,RUST,bold=True)
    a.dot(24,280,6,PALE,GRAY,1.8)
    a.text(41,286,"已见过的其他通路",17,MUTED)
    a.arrow(215,280,253,280,TEAL,2.5)
    a.text(266,286,"实际移动",17,MUTED)
    for x,label in ((593,"步数"),(702,"执行状态"),(834,"新增材料")):
        a.center(x,74,label,18,MUTED,bold=True)
    a.line(568,88,883,88,LINE,1.4)
    for i,label in enumerate(("途中","途中","已抵达","发问并获答")):
        y=121+43*i
        if i==3:
            a.rect(562,y-27,325,41,GREEN,r=5)
        col=TEAL if i==3 else INK
        a.center(593,y,str(25+i),18,col,bold=True,latin=True)
        a.center(702,y,label,18,col,bold=i==3)
        a.center(834,y,"1" if i==3 else "0",19,col,bold=True,latin=True)
    a.center(724,292,"到达目的地后再决定如何开口",17,MUTED)
    a.save("itinerary")


def addressee():
    """The same book choice under two delivery conditions on held-out trials."""
    import json
    from pathlib import Path
    src = Path(__file__).resolve().parents[1]/"results/study/memory_test.json"
    trials={(t["condition"],t["received"]):t for t in json.loads(src.read_bytes())["trials"]
            if t["case"]=="students" and t["topic"]=="约见时应该拿的书"}
    u=trials["addressed",True]
    assert (u["who"],u["other"],u["old"],u["update"]) == ("watson","soames","地图册","法文词典")
    a=Art(175,"仅改变低语对象，比较华生选择的书")
    a.text(7,22,"原约定带地图册",19,INK,bold=True)
    a.text(184,22,"低语改为法文词典",18,MUTED)
    a.line(7,34,411,34,LINE)
    cameo(a,52,98,"holmes",.83)
    a.text(12,155,"福尔摩斯",18,BLUE,bold=True)
    a.line(88,99,175,99,MUTED,2.4)
    a.center(133,88,"二选一",16,MUTED)
    a.line(429,4,429,167,LINE)
    a.text(450,22,"华生的选择",19,INK,bold=True)
    a.center(645,22,"仅个人记录",18,MUTED,bold=True)
    a.center(807,22,"补充传递关系",18,MUTED,bold=True)
    a.line(447,34,893,34,LINE)
    for j,received in enumerate([True,False]):
        y=69+j*64
        color=TEAL if received else BLUE
        a.path(f"M175 99 V{y} H224",color,2.4)
        a.arrow(224,y,268,y,color,2.4)
        cameo(a,301,y,"watson" if received else "soames",.69)
        a.text(337,y+6,"华生" if received else "苏姆斯",18,INK,bold=True)
        a.text(449,y+6,"本人听见" if received else "本人未听见",17,INK)
        for col,cond in [(645,"projected"),(807,"addressed")]:
            r=trials[cond,received]
            good=r["correct"]
            a.rect(col-67,y-19,134,38,GREEN if good else SAND,r=4)
            a.center(col-10,y+7,r["answer"],18,TEAL if good else RUST,bold=True)
            if good:
                a.path(f"M{col+37} {y} l5 5 l9 -11",TEAL,2.8)
            else:
                a.path(f"M{col+38} {y-6} l12 12 M{col+38} {y+6} l12 -12",RUST,2.8)
    a.save("addressee")


if __name__ == "__main__":
    interaction()
    evidence()
    itinerary()
    addressee()
