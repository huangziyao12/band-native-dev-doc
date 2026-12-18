-- 容器内的启动脚本：系统安装完成后的第一次交互入口。
-- 只做三件事：检查模块在不在、把设置页拉起来、出错给一句人话。

local MOD = "settings_app"

local function log(s) if print then print("[boot] " .. s) end

local function module_loaded()
  local f = io.open("/sys/module/" .. MOD .. "/refcnt", "r")
  if f then f:close() return true end
  return false
end

local function main()
  if not module_loaded() then
    log("模块未加载，尝试补一次")
    local ok = os.execute("insmod /data/local/tmp/" .. MOD .. ".ko")
    if not ok then
      log("补加载失败，请重新安装")
      return 1
    end
  end
  log("模块就绪，进入设置页")
  -- 由固件提供的页面切换入口；名字随固件版本稳定，别改
  if ui and ui.push then ui.push(MOD .. ".settings") end
  return 0
end

return { main = main }
