// 在隔离临时目录打开离线报告，禁止前台和外部请求。
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");
const os = require("node:os");
const {pathToFileURL} = require("node:url");
const {execFileSync} = require("node:child_process");
const bundled = path.join(os.homedir(), ".cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules");
const {chromium} = require(require.resolve("playwright", {paths:[__dirname,bundled]}));
const edge = path.join(process.env["ProgramFiles(x86)"] || "", "Microsoft/Edge/Application/msedge.exe");

async function verify(page){
  const errors=[], external=[];
  page.on("pageerror", e=>errors.push(e.message));
  page.on("console", e=>{if(e.type()==="error") errors.push(e.text())});
  page.on("request", r=>{if(!r.url().startsWith("file:")) external.push(r.url())});
  const html = execFileSync(process.env.PYTHON || "python",
    ["-B","-X","utf8",path.join(__dirname,"test_visuals.py"),"--demo"],
    {windowsHide:true,encoding:"utf8",cwd:path.resolve(__dirname,"..")});
  const folder = fs.mkdtempSync(path.join(os.tmpdir(),"审查 离线报告-"));
  const file = path.join(folder,"对照.html");
  try{
    fs.writeFileSync(file,html);
    await page.goto(pathToFileURL(file).href);
    assert.deepEqual(errors,[]);
    const text = id=>page.locator("#"+id).innerText();
    assert.equal(await page.locator("#revision").inputValue(),"2");
    assert.equal(await text("count"),"显示 3 / 3 项");
    assert.match(await text("overview"),/不通过/);
    assert.match(await text("flow"),/不可达.*未开放/);
    assert.match(await text("flow"),/缺证据/);
    assert.match(await text("checks"),/未执行前台测试/);
    await page.locator("#issues summary").first().click();
    assert.match(await text("issues"),/补丁补充重试入口/);
    assert.match(await text("overview"),/保留原裁决.*示例缺口/);
    assert.match(await text("issues"),/所给记录 · 回归测试版 · 解析失败后重试/);
    assert.match(await text("issues"),/本轮实测 · 补证环境 · 再次解析/);
    for(const id of ["issues","checks"]) assert.match(await text(id),/<\/script><img src=.*原文/);
    assert.equal(await page.locator("img").count(),0);
    assert.equal(await page.evaluate(()=>window.bad),undefined);
    await page.selectOption("#state","verifying");
    await page.selectOption("#level","P1");
    assert.equal(await text("count"),"显示 1 / 3 项");
    assert.match(await text("issues"),/F-001/);
    await page.selectOption("#level","S");
    assert.match(await text("issues"),/没有符合/);
    await page.click("#clear");
    assert.equal(await text("count"),"显示 3 / 3 项");
    await page.selectOption("#revision","1");
    assert.match(await text("overview"),/首审/);
    assert.doesNotMatch(await text("issues"),/待验证修复/);
    await page.selectOption("#level","R");
    assert.match(await text("issues"),/F-002/);
    await page.selectOption("#revision","2");
    assert.equal(await text("count"),"显示 3 / 3 项");
    await page.locator("#flow summary").click();
    assert.match(await text("flow"),/flowchart LR/);
    for(const width of [1280,360]){
      await page.setViewportSize({width,height:760});
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth),true);
    }
    assert.deepEqual(errors,[]);
    assert.deepEqual(external,[]);
    console.log("通过：轮次、状态与等级筛选，证据转义，模型标记，桌面及窄屏，无外部请求。");
  } finally {
    if(fs.existsSync(file)) fs.unlinkSync(file);
    fs.rmdirSync(folder);
  }
}

async function main(){
  const browser = await chromium.launch({headless:true,
    executablePath:process.env.CHROMIUM_PATH || (fs.existsSync(edge)?edge:undefined)});
  try{
    const page=await browser.newPage({offline:true});
    page.setDefaultTimeout(4000);
    await verify(page);
  } finally {
    await browser.close();
  }
}
main().catch(err=>{console.error(err);process.exitCode=1});
