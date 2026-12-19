"""Native Google Sheets projection. Only dashboard formulas are executable."""
from collections import Counter
from string import ascii_uppercase

NAVY="18334A"
TEAL="087568"
PAPER="F0F6F7"
WHITE="FFFFFF"
INK="19394E"
TABS={"Dashboard":431201,"Leads":0,"Conversations":431202,"Tasks":431203,"Escalations":431204}
WIDTHS={"Leads":[182,275,142,125,118,245,174,174,135,110,190,215],
        "Conversations":[172,254,126,325,370,255,158,90,108,190,192,175],
        "Tasks":[176,125,122,182,214,280,175,370,190],
        "Escalations":[172,248,134,340,328,162,190,196,190],
        "Dashboard":[112]*8}


def color(code):
    return dict(zip(("red","green","blue"),[int(code[i:i+2],16)/255 for i in (0,2,4)]))


def area(s,r,end,c,n):
    return dict(sheetId=s,startRowIndex=r,endRowIndex=end,startColumnIndex=c,endColumnIndex=n)


def size(s,axis,start,end,px):
    return {"updateDimensionProperties":{"range":dict(sheetId=s,dimension=axis,startIndex=start,endIndex=end),
            "properties":{"pixelSize":px},"fields":"pixelSize"}}


def fmt(bg,fg=INK,bold=False,pt=10,align="LEFT",pattern=None):
    style=dict(backgroundColor=color(bg),verticalAlignment="MIDDLE",horizontalAlignment=align,
               wrapStrategy="WRAP",textFormat=dict(fontFamily="Arial",fontSize=pt,bold=bold,foregroundColor=color(fg)),
               padding=dict(left=8,right=6,top=4,bottom=4))
    if pattern:
        style["numberFormat"]={"type":"DATE_TIME","pattern":pattern}
    return style


def value(x):
    if x=="" or x is None:
        return {}
    return {"userEnteredValue":{"numberValue":x} if isinstance(x,(int,float)) else {"stringValue":str(x)}}


def put(s,r,c,rows,fields="userEnteredValue"):
    return {"updateCells":{"start":dict(sheetId=s,rowIndex=r,columnIndex=c),"rows":[{"values":row} for row in rows],"fields":fields}}


def dash(s,now):
    req=[]
    def block(row,col,span,x,bg=WHITE,fg=INK,bold=False,pt=11,align="LEFT",formula=False,pattern=None):
        if span>1:
            req.append({"mergeCells":{"range":area(s,row-1,row,col,col+span),"mergeType":"MERGE_ALL"}})
        cell={"userEnteredValue":{"formulaValue":x}} if formula else value(x)
        cell["userEnteredFormat"]=fmt(bg,fg,bold,pt,align,pattern)
        req.append(put(s,row-1,col,[[cell]],"userEnteredValue,userEnteredFormat"))
    for row,height in enumerate([56,34,12,30,58,14,35,33,33,33,33,33,12,35,33,33,33,33,12,32,35],1):
        req.append(size(s,"ROWS",row-1,row,height))
    block(1,0,8,"BookLeaf   /   Publishing enquiries",NAVY,WHITE,True,19)
    block(2,0,5,"Airtable records   •   All dates and times in IST",PAPER)
    block(2,5,1,"Last sync",PAPER,TEAL,True,10)
    block(2,6,2,now,PAPER,TEAL,True,10,"RIGHT",pattern="dd mmm yyyy  hh:mm")
    for i,(label,formula) in enumerate([
            ("LEAD RECORDS","COUNTA(Leads!K2:K)"),("CONVERSATIONS","COUNTA(Conversations!K2:K)"),
            ("OPEN TASKS",'COUNTIFS(Tasks!I2:I,"<>",Tasks!B2:B,"<>Done")'),
            ("ESCALATIONS","COUNTA(Escalations!H2:H)")]):
        bg=["DBF2EA","E4EEF8","FFF1D6","FBE6E1"][i]
        block(4,i*2,2,label,bg,INK,True,10,"CENTER")
        block(5,i*2,2,"="+formula,bg,INK,True,24,"CENTER",True)
    for row,l,r in [(7,"Lead status","Conversation intent"),(14,"Task workload","Slack notifications")]:
        block(row,0,4,l,TEAL,WHITE,True)
        block(row,4,4,r,NAVY,WHITE,True)
    def metric(row,col,label,expr):
        bg=PAPER if row%2==0 else WHITE
        block(row,col,3,label,bg)
        block(row,col+3,1,"="+expr,bg,TEAL,True,12,"RIGHT",True)
    for n,status in enumerate(["New","Contacted","Qualified","Escalated","Closed"],8):
        metric(n,0,status,f'COUNTIF(Leads!D2:D,"{status}")')
    for n,intent in enumerate(["FAQ","LeadQualify","Escalate","Unknown"],8):
        metric(n,4,"Lead qualification" if intent=="LeadQualify" else intent,f'COUNTIF(Conversations!C2:C,"{intent}")')
    metric(12,4,"Flagged for review",'COUNTIF(Conversations!H2:H,"Yes")')
    for n,status in enumerate(["Todo","In Progress","Done"],15):
        metric(n,0,status,f'COUNTIF(Tasks!B2:B,"{status}")')
    metric(18,0,"Overdue and still open",'COUNTIFS(Tasks!A2:A,">0",Tasks!A2:A,"<"&NOW(),Tasks!B2:B,"<>Done")')
    for n,(label,states) in enumerate([("Accepted by Slack",["Accepted"]),("Failed or unconfirmed",["Failed","Unconfirmed"]),
                                  ("Pending or disabled",["Pending","Disabled"]),("Unknown or local test",["Unknown","Local test"])],15):
        metric(n,4,label,"+".join(f'COUNTIF(Escalations!C2:C,"{x}")' for x in states))
    block(20,0,6,"Distinct lead email addresses",PAPER,INK,True)
    block(20,6,2,'=IFERROR(COUNTUNIQUE(FILTER(ARRAYFORMULA(LOWER(TRIM(Leads!B2:B))),Leads!B2:B<>"")),0)',PAPER,TEAL,True,12,"RIGHT",True)
    block(21,0,8,"Includes test records. Edit lead and task details in Airtable. The next sync refreshes these reports.",NAVY,WHITE,False,10)
    return req


def publish(book,sid,data,now,*,install=False):
    meta=book.get(spreadsheetId=sid,fields="sheets(properties)").execute()
    props={x["properties"]["title"]:x["properties"] for x in meta["sheets"]}
    if install:
        if set(props)!={"Leads"} or props["Leads"]["sheetId"]!=0:
            raise ValueError("Initial layout already changed")
    elif any(props.get(k,{}).get("sheetId")!=s for k,s in TABS.items()):
        raise ValueError("Missing managed reporting tab")
    names=list(data)
    old=book.values().batchGet(spreadsheetId=sid,ranges=[k+"!A:L" for k in names if k in props],
            valueRenderOption="FORMULA").execute()["valueRanges"]
    previous={k:v.get("values",[]) for k,v in zip([n for n in names if n in props],old)}
    if install:
        legacy=previous["Leads"]
        if legacy[0]!=["Name","Email","Phone","Status","Source","Notes","CreatedAt"]:
            raise ValueError("Unrecognized existing Leads header")
        emails={r[1].strip().lower() for r in data["Leads"][1:]}
        if any(len(r)>7 or len(r)<2 or r[1].strip().lower() not in emails or
               any(r[i] for i in (2,5) if len(r)>i) for r in legacy[1:]):
            raise ValueError("Resolve spreadsheet-only data before installing")
    req=[]
    for title,s in TABS.items():
        if title not in props:
            req.append({"addSheet":{"properties":dict(title=title,sheetId=s,index=list(TABS).index(title),
                gridProperties={"rowCount":max(1000,len(data.get(title,[]))+50),"columnCount":len(WIDTHS[title])})}})
        elif title in data and props[title]["gridProperties"]["rowCount"]<len(data[title]):
            req.append({"appendDimension":{"sheetId":s,"dimension":"ROWS","length":len(data[title])-props[title]["gridProperties"]["rowCount"]+50}})
        if install:
            req.append({"updateSheetProperties":{"properties":{"sheetId":s,"gridProperties":{"hideGridlines":True,
                "frozenRowCount":0 if title=="Dashboard" else 1},"tabColorStyle":{"rgbColor":color(TEAL if title in ("Leads","Conversations") else NAVY)}},
                "fields":"gridProperties.hideGridlines,gridProperties.frozenRowCount,tabColorStyle"}})
            for i,w in enumerate(WIDTHS[title]):
                req.append(size(s,"COLUMNS",i,i+1,w))
    if install:
        req+=dash(TABS["Dashboard"],now)
    else:
        req.append(put(TABS["Dashboard"],1,6,[[value(now)]]))
    for name,rows in data.items():
        s=TABS[name]
        before=previous.get(name,[])
        upgrade = (name=="Conversations" and not install and before and
                   before[0]==rows[0][:5]+["Model","Latency ms"]+rows[0][7:11])
        if upgrade:
            if any(len(r)>11 for r in before):
                raise ValueError("Column L is occupied")
            if props[name]["gridProperties"]["columnCount"] == 11:
                req.append({"appendDimension":{"sheetId":s,"dimension":"COLUMNS","length":1}})
            for j in (5,6,11):
                req.append(size(s,"COLUMNS",j,j+1,WIDTHS[name][j]))
        if not install and not upgrade and (not before or before[0][:len(rows[0])]!=rows[0]):
            raise ValueError("Managed header changed in "+name)
        n=len(rows[0])
        last=max(len(rows),len(before))
        cells=[]
        for i,r in enumerate(rows):
            line=[]
            for j,v in enumerate(r):
                c=value(v)
                if i and name=="Leads" and j==11 and v:
                    c=value("@")
                    c["chipRuns"]=[{"startIndex":0,"chip":{"personProperties":{"email":v}}}]
                if not i:
                    style=fmt(NAVY,WHITE,True)
                else:
                    bg=PAPER if i%2==0 else WHITE
                    fg=INK
                    status=rows[0][j] in ("Status","Slack","Intent")
                    if status and v in ("Escalated","Escalate","Failed","Unconfirmed"):
                        bg,fg="FCE5DF","982D23"
                    elif status and v in ("Qualified","LeadQualify","Accepted","Done"):
                        bg,fg="DDF4EC","076047"
                    elif status and v in ("Todo","Pending"):
                        bg,fg="FFF0D5","804D00"
                    style=fmt(bg,fg,status,10,pattern="dd mmm yyyy hh:mm" if rows[0][j].endswith(" IST") else None)
                c["userEnteredFormat"]=style
                line.append(c)
            cells.append(line)
        if last>len(rows):
            cells.extend([[{} for _ in range(n)] for _ in range(last-len(rows))])
        req.append(put(s,0,0,cells,"userEnteredValue,userEnteredFormat,chipRuns" if name=="Leads" else "userEnteredValue,userEnteredFormat"))
        req.append(size(s,"ROWS",0,1,40))
        if len(rows)>1:
            req.append({"autoResizeDimensions":{"dimensions":{"sheetId":s,"dimension":"ROWS","startIndex":1,"endIndex":len(rows)}}})
        if install or upgrade or len(before)!=len(rows):
            req.append({"setBasicFilter":{"filter":{"range":area(s,0,max(2,len(rows)),0,n)}}})
    book.batchUpdate(spreadsheetId=sid,body={"requests":req}).execute()
