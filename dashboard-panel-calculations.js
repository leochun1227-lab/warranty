// Server build only. This file is never loaded by index.html.
function buildRemainingStatusColumns(rows){
  const total=rows.reduce((sum,row)=>sum+Number(row.count||0),0);
  const maximum=Math.max(1,...rows.map(row=>Number(row.count||0)));
  return rows.map(row=>({...row,percent:total?row.count/total*100:0,heightPct:row.count/maximum*100}));
}
function buildDashboardPanelCache(){
  const previousClaim=activeClaim,previousMonth=activeMonth;
  const views={};
  try{
    for(const key of Object.keys(team.views||{})){
      activeClaim=key;
      const view=currentView(),latest=latestDateForView();
      const monthlyWorkload=buildEmployeeMonthlyWorkloadData();
      const remainingStatus={},repairCostDistribution={};
      const statusMonths=new Set([...availableDashboardMonths(),...monthlyWorkload.columns.map(col=>col.month)]);
      for(const month of Array.from(statusMonths).filter(month=>month<=latest.slice(0,7)).sort()){
        const end=month===latest.slice(0,7)?latest:monthEndISO(month);
        const snapshot=periodSnapshotForBounds(monthStartISO(month),end);
        let costs=snapshot?.repairCostDistribution;
        if(costs==null&&snapshot?.approvalTicketRows!=null)costs=repairCostDistributionFromApprovedRows(monthStartISO(month),end);
        if(costs==null&&snapshot?.summary?.approvedTickets===0)costs=[];
        if(costs!=null){
          const definitions=repairCostBucketDefs();
          const rows=arrayFromMaybe(costs).map(row=>{
            const bucket=definitions.find(bucket=>bucket.label===row.label);
            return {key:bucket?repairCostBucketKey(bucket):clean(row.key),label:clean(row.label),count:Number(row.count||0),total:Number(row.total||0)};
          });
          const total=rows.reduce((sum,row)=>sum+row.total,0),maximum=Math.max(1,...rows.map(row=>row.total));
          const ticketCount=rows.reduce((sum,row)=>sum+row.count,0),maximumTickets=Math.max(1,...rows.map(row=>row.count));
          repairCostDistribution[month]={end,total,ticketCount,rows:rows.map(row=>({...row,percent:total?row.total/total*100:0,heightPct:row.total/maximum*100,ticketPercent:ticketCount?row.count/ticketCount*100:0,ticketHeightPct:row.count/maximumTickets*100}))};
        }
        const daily=view.dailyCriticalRows||{};
        let source=null;
        if(Object.prototype.hasOwnProperty.call(daily,end))source=arrayFromMaybe(daily[end]);
        else if(snapshot?.currentCriticalRows!=null)source=arrayFromMaybe(snapshot.currentCriticalRows);
        else if(end===latest&&view.currentCriticalRows!=null)source=arrayFromMaybe(view.currentCriticalRows);
        let rows=null;
        if(source!==null){
          const counts=new Map(),ids=new Set();
          source.forEach(row=>{
            const id=clean(row.id||row.ticketId||row.TicketID);
            if(id&&ids.has(id))return;
            if(id)ids.add(id);
            const label=clean(row.status)||"Unknown";
            counts.set(label,(counts.get(label)||0)+1);
          });
          rows=Array.from(counts,([label,count])=>({label,count}));
        }else if(end===latest&&view.statusMix!=null){
          rows=arrayFromMaybe(view.statusMix).map(row=>({label:clean(row.label||row.status)||"Unknown",count:Number(row.count||row.value||0)}));
        }
        if(rows!==null){
          rows=rows.filter(row=>row.count>0).sort((a,b)=>b.count-a.count||a.label.localeCompare(b.label));
          remainingStatus[month]={end,rows:buildRemainingStatusColumns(rows)};
        }
      }
      views[key]={monthlyWorkload,remainingStatus,repairCostDistribution};
    }
  }finally{activeClaim=previousClaim;activeMonth=previousMonth;}
  return {schema:5,approvalHistoryStart:"2026-06",repairCostColumns:1,repairCostMetric:"tickets",generatedAt:team.generatedAt,views};
}
function buildEmployeeMonthlyWorkloadData(){
  // Read calendar-month snapshots directly: never use the selected-period
  // fallback or cumulative employee totals for historical monthly counts.
  const latest=latestDateForView(),current=monthKeyFromDate(latest);
  const previous=monthKeyFromDate(addDaysISO(monthStartISO(current),-1));
  const prior=monthKeyFromDate(addDaysISO(monthStartISO(previous),-1));
  const months=new Set([...availableDashboardMonths(),current,previous,prior]);
  Object.keys(currentView().periodSnapshots||currentView().period_summaries||{}).forEach(key=>{
    const match=key.match(/^(\d{4}-\d{2})-01[|_](\d{4}-\d{2}-\d{2})$/);
    if(match&&match[2]===monthEndISO(match[1]))months.add(match[1]);
  });
  const names=employeeDirectoryNames().filter(name=>!isEmployeeExited(name)&&!isOtherTeamAssignRow(name));
  const employees=new Map(names.map(name=>[employeeStatusKey(name),{name,values:{}}]));
  // May 2026 is a partial source month; approval history begins in June.
  const columns=Array.from(months).filter(month=>month>="2026-06"&&month<=current).sort().map(month=>{
    const end=month===current?latest:monthEndISO(month);
    const snapshot=periodSnapshotForBounds(monthStartISO(month),end);
    const known=!!snapshot&&(snapshot.employeeApprovalRows!=null||(snapshot.summary?.approvedTickets===0&&snapshot.summary?.unapprovedTickets===0));
    let total=0,assignedApproved=0,assignedUnapproved=0;
    if(known)arrayFromMaybe(snapshot.employeeApprovalRows).forEach(row=>{
      const name=teamAssignDisplayName(row.name||row.employee||row.owner),key=employeeStatusKey(name);
      const approved=Number(row.approved??row.approvedTickets??0)||0;
      const unapproved=Number(row.unapproved??row.unapprovedTickets??0)||0;
      if(!employees.has(key))employees.set(key,{name,values:{}});
      const employee=employees.get(key);
      employee.values[month]=(employee.values[month]||0)+approved+unapproved;
      assignedApproved+=approved;
      assignedUnapproved+=unapproved;
      total+=approved+unapproved;
    });
    // Match the Removed decision total, including tickets without a named owner.
    if(known){
      const missing=Math.max(0,Number(snapshot.summary?.approvedTickets||0)-assignedApproved)+Math.max(0,Number(snapshot.summary?.unapprovedTickets||0)-assignedUnapproved);
      if(missing){
        const name=teamAssignDisplayName("Other"),key=employeeStatusKey(name);
        if(!employees.has(key))employees.set(key,{name,values:{}});
        const other=employees.get(key);
        other.values[month]=(other.values[month]||0)+missing;
        total+=missing;
      }
    }
    return {month,end,known,total:known?total:null,average:known&&names.length?total/names.length:null,
      tone:month===current?"current":month===previous?"previous":month===prior?"prior":""};
  });
  const rows=Array.from(employees.values()).filter(row=>!isOtherTeamAssignRow(row.name)||Object.values(row.values).some(value=>value>0));
  rows.sort((a,b)=>Number(isOtherTeamAssignRow(a.name))-Number(isOtherTeamAssignRow(b.name))||a.name.localeCompare(b.name));
  rows.forEach(row=>columns.forEach(col=>{row.values[col.month]=col.known?(row.values[col.month]||0):null;}));
  const totals={name:"Team total",values:Object.fromEntries(columns.map(col=>[col.month,col.total]))};
  const average={name:"Average / employee",values:Object.fromEntries(columns.map(col=>[col.month,col.average]))};
  const currentDays=Number(latest.slice(8,10)),previousDays=Number(monthEndISO(previous).slice(8,10));
  [...rows,totals,average].forEach(row=>{
    row.dailySpeed={current:row.values[current]==null?null:row.values[current]/currentDays,previous:row.values[previous]==null?null:row.values[previous]/previousDays};
    row.change=employeeMonthlyChange(row.dailySpeed.current,row.dailySpeed.previous);
  });
  const data={columns,rows,current,previous,prior,latest,comparison:{current,previous,basis:"calendar-days",currentDays,previousDays},headcount:names.length,totals,average};
  data.exportRows=buildEmployeeMonthlyWorkloadExportRows(data);
  return data;
}
function employeeMonthlyChange(current,previous){
  if(current==null||previous==null)return {text:"—",tone:"flat"};
  if(previous===0)return {text:current===0?"0.0%":"N/A",tone:"flat"};
  const value=(current-previous)/previous*100;
  return {text:`${value>0?"+":""}${value.toFixed(1)}%`,tone:value>0?"up":value<0?"down":"flat"};
}
function buildEmployeeMonthlyWorkloadExportRows(data){
  const makeRow=(row,name=row.name)=>[name,...data.columns.map(col=>row.values[col.month]??""),row.change.text];
  return [["Employee",...data.columns.map(col=>`${col.month}${col.month===data.current?" (MTD)":""}`),`Daily speed MoM % (${data.current}: ${data.comparison.currentDays} calendar days vs ${data.previous}: ${data.comparison.previousDays} calendar days)`],
    makeRow(data.totals),makeRow(data.average,`Average / employee (${data.headcount} active employees)`),...data.rows.map(row=>makeRow(row))];
}
