-- 安装器：负责把 .ko 抬进内核、把资源铺到目录、把版本登记到设备。
-- 这个文件被打进 p67 容器，由系统的安装入口执行。
--
-- 约定（改之前想清楚）：
--   * 幂等：反复执行不应产生副作用。已加载就先卸载再加载。
--   * 不 rmmod 别人：只卸载自己加载过的模块名。
--   * 出错就退，别留半截状态。

local MOD_NAME = "settings_app"
local MOD_PATH = "/data/local/tmp/" .. MOD_NAME .. ".ko"
local RES_DIR  = "/data/local/tmp/" .. MOD_NAME .. "/res"
local CFG_VER  = "settings_app/installed_version"

local function log(msg)
  -- 设备端日志入口；不同固件版本可能有别名，这里做了兜底
  if print then print("[installer] " .. msg) end
end

local function exists(path)
  local f = io.open(path, "r")
  if f then f:close() return true end
  return false
end

local function read_all(path)
  local f = io.open(path, "rb")
  if not f then return nil end
  local s = f:read("*a")
  f:close()
  return s
end

local function write_all(path, data)
  local f = io.open(path, "wb")
  if not f then return false end
  f:write(data)
  f:close()
  return true
end

local function copy(src, dst)
  local data = read_all(src)
  if not data then return false end
  return write_all(dst, data)
end

-- 1. 资源：容器里的每个文件都按原名铺出去
local function deploy_assets(root)
  local files = root and root.list and root.list("assets") or {}
  if #files == 0 then
    log("容器里没有 assets 目录，跳过资源部署")
    return true
  end
  for _, name in ipairs(files) do
    local dst = RES_DIR .. "/" .. name
    if not copy(root.path("assets/" .. name), dst) then
      log("资源写入失败：" .. dst)
      return false
    end
  end
  log("资源已部署到 " .. RES_DIR .. "（" .. #files .. " 个）")
  return true
end

-- 2. 内核模块：先卸再装，保证跑的是新版本
local function load_module()
  if not exists(MOD_PATH) then
    log("找不到模块：" .. MOD_PATH)
    return false
  end
  if exists("/sys/module/" .. MOD_NAME) then
    log("已加载，先卸载")
    if not os.execute("rmmod " .. MOD_NAME) then
      log("卸载失败，可能被别的模块引用；放弃本次安装")
      return false
    end
  end
  local ok = os.execute("insmod " .. MOD_PATH)
  if not ok then
    log("insmod 失败：看 dmesg 里的最后一屏")
    return false
  end
  log("模块已加载")
  return true
end

-- 3. 版本登记：让设置页和后续升级能判断
local function record_version(ver)
  local ok = write_all("/data/local/tmp/" .. MOD_NAME .. "/VERSION", ver)
  if not ok then log("版本号写入失败（不影响运行）") end
  return ok
end

local function main(env)
  log("开始安装")
  local ver = env and env.version or "0.2.0"

  local root = env and env.root or nil
  if not deploy_assets(root) then return 1 end
  if not load_module() then return 2 end
  record_version(ver)

  log("安装完成：" .. MOD_NAME .. " " .. ver)
  return 0
end

return { main = main }
