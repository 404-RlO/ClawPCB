const pcb=(await eda.dmt_EditorControl.openDocument("cd2656a72c964a088d74509fd55a7808"));
const ready=await eda.dmt_EditorControl.waitForDocumentReady(pcb||"cd2656a72c964a088d74509fd55a7808",60000);
if(!ready||ready.ok===false)throw Error('not ready');
const count=(await eda.pcb_PrimitiveComponent.getAll()).length;
if(count!==125)throw Error('component count');
let rebuilt=null,saved=null;
if(REBUILD){rebuilt=(await eda.pcb_PrimitivePour.rebuildAllCopperRegions()).length;saved=await eda.pcb_Document.save()}
const drc=await eda.pcb_Drc.checkDetailed();
const ratlines=await eda.pcb_Document.getRatlines();
const second=await eda.pcb_Document.getRatlines();
return {count,rebuilt,saved,drc,ratlines,second};
