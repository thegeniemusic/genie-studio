const std = @import("std");

const INDEX_HTML = @embedFile("ui/index.html");
const MOBILE_HTML = @embedFile("ui/mobile.html");
const BRAND_SYMBOL_AMBER = @embedFile("ui/genie_symbol_amber.png");
const BRAND_SYMBOL_BLACK = @embedFile("ui/genie_symbol_black.png");
const BRAND_ICON = @embedFile("ui/genie_icon_180.png");

// macOS Darwin POSIX socket & stdio externs (pure Zig 0.17.1)
const AF_INET: c_int = 2;
const SOCK_STREAM: c_int = 1;
const SOL_SOCKET: c_int = 0xffff;
const SO_REUSEADDR: c_int = 0x0004;
const SEEK_SET: c_int = 0;
const SEEK_END: c_int = 2;

const SockAddrIn = extern struct {
    sin_len: u8 = @sizeOf(SockAddrIn),
    sin_family: u8 = AF_INET,
    sin_port: u16 = 0,
    sin_addr: u32 = 0,
    sin_zero: [8]u8 = .{ 0, 0, 0, 0, 0, 0, 0, 0 },
};

const FILE = opaque {};

extern "c" fn socket(domain: c_int, sock_type: c_int, protocol: c_int) c_int;
extern "c" fn setsockopt(fd: c_int, level: c_int, optname: c_int, optval: *const anyopaque, optlen: u32) c_int;
extern "c" fn bind(fd: c_int, addr: *const SockAddrIn, addrlen: u32) c_int;
extern "c" fn listen(fd: c_int, backlog: c_int) c_int;
extern "c" fn getsockname(fd: c_int, addr: *SockAddrIn, addrlen: *u32) c_int;
extern "c" fn accept(fd: c_int, addr: ?*SockAddrIn, addrlen: ?*u32) c_int;
extern "c" fn read(fd: c_int, buf: [*]u8, count: usize) isize;
extern "c" fn write(fd: c_int, buf: [*]const u8, count: usize) isize;
extern "c" fn close(fd: c_int) c_int;

extern "c" fn fopen(path: [*:0]const u8, mode: [*:0]const u8) ?*FILE;
extern "c" fn fread(ptr: [*]u8, size: usize, nmemb: usize, stream: *FILE) usize;
extern "c" fn fwrite(ptr: [*]const u8, size: usize, nmemb: usize, stream: *FILE) usize;
extern "c" fn fseek(stream: *FILE, offset: c_long, whence: c_int) c_int;
extern "c" fn ftell(stream: *FILE) c_long;
extern "c" fn fclose(stream: *FILE) c_int;
extern "c" fn rename(old: [*:0]const u8, new: [*:0]const u8) c_int;
extern "c" fn system(command: [*:0]const u8) c_int;
extern "c" fn popen(command: [*:0]const u8, mode: [*:0]const u8) ?*FILE;
extern "c" fn pclose(stream: *FILE) c_int;

pub const ServerContext = struct {
    listen_fd: c_int,
    port: u16,
    vault_path: []const u8,
    backup_path: []const u8,
    studio_dir: []const u8,
};

pub fn initServer(vault_path: []const u8, backup_path: []const u8, studio_dir: []const u8) !ServerContext {
    const fd = socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0) return error.SocketFailed;
    errdefer _ = close(fd);

    var opt: c_int = 1;
    _ = setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &opt, @sizeOf(c_int));

    // Bind 0.0.0.0 so iPhone/iPad on local Wi-Fi can open /mobile via QR code
    const addr = SockAddrIn{
        .sin_family = AF_INET,
        .sin_port = 0, // Ephemeral port
        .sin_addr = 0, // INADDR_ANY
    };

    if (bind(fd, &addr, @sizeOf(SockAddrIn)) < 0) {
        return error.BindFailed;
    }
    if (listen(fd, 32) < 0) {
        return error.ListenFailed;
    }

    var bound_addr = SockAddrIn{};
    var addr_len: u32 = @sizeOf(SockAddrIn);
    if (getsockname(fd, &bound_addr, &addr_len) < 0) {
        return error.GetSockNameFailed;
    }
    const port = std.mem.bigToNative(u16, bound_addr.sin_port);

    return ServerContext{
        .listen_fd = fd,
        .port = port,
        .vault_path = vault_path,
        .backup_path = backup_path,
        .studio_dir = studio_dir,
    };
}

pub fn serveForever(ctx: ServerContext) void {
    const gpa = std.heap.c_allocator;
    while (true) {
        var client_addr = SockAddrIn{};
        var client_len: u32 = @sizeOf(SockAddrIn);
        const client_fd = accept(ctx.listen_fd, &client_addr, &client_len);
        if (client_fd < 0) continue;
        handleClient(gpa, client_fd, ctx) catch {};
        _ = close(client_fd);
    }
}

fn writeAll(fd: c_int, data: []const u8) void {
    var sent: usize = 0;
    while (sent < data.len) {
        const n = write(fd, data.ptr + sent, data.len - sent);
        if (n <= 0) return;
        sent += @intCast(n);
    }
}

fn sendResponse(fd: c_int, status: []const u8, content_type: []const u8, body: []const u8) void {
    var hdr_buf: [512]u8 = undefined;
    const hdr = std.fmt.bufPrint(
        &hdr_buf,
        "HTTP/1.1 {s}\r\nContent-Type: {s}\r\nContent-Length: {d}\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n",
        .{ status, content_type, body.len },
    ) catch return;
    writeAll(fd, hdr);
    writeAll(fd, body);
}

fn dupeZ(allocator: std.mem.Allocator, s: []const u8) ![:0]u8 {
    const out = try allocator.allocSentinel(u8, s.len, 0);
    @memcpy(out, s);
    return out;
}

fn runCaptureCommand(allocator: std.mem.Allocator, cmd: []const u8) ![]u8 {
    const cmd_z = try dupeZ(allocator, cmd);
    defer allocator.free(cmd_z);
    const pipe = popen(cmd_z.ptr, "r") orelse return error.PopenFailed;
    defer _ = pclose(pipe);

    var out = std.ArrayList(u8).empty;
    errdefer out.deinit(allocator);
    var chunk: [4096]u8 = undefined;
    while (true) {
        const n = fread(&chunk, 1, chunk.len, pipe);
        if (n == 0) break;
        try out.appendSlice(allocator, chunk[0..n]);
    }
    return out.toOwnedSlice(allocator);
}

fn readFileAllocC(allocator: std.mem.Allocator, path: []const u8) ![]u8 {
    const path_z = try dupeZ(allocator, path);
    defer allocator.free(path_z);
    const f = fopen(path_z.ptr, "rb") orelse return error.FileNotFound;
    defer _ = fclose(f);
    _ = fseek(f, 0, SEEK_END);
    const sz_l = ftell(f);
    if (sz_l < 0) return error.FileReadFailed;
    const sz: usize = @intCast(sz_l);
    _ = fseek(f, 0, SEEK_SET);
    const buf = try allocator.alloc(u8, sz);
    errdefer allocator.free(buf);
    if (sz > 0) {
        const rd = fread(buf.ptr, 1, sz, f);
        if (rd != sz) return error.FileReadFailed;
    }
    return buf;
}

fn writeTempFile(path: [*:0]const u8, data: []const u8) !void {
    const f = fopen(path, "wb") orelse return error.WriteFailed;
    defer _ = fclose(f);
    if (data.len > 0) {
        if (fwrite(data.ptr, 1, data.len, f) != data.len) return error.WriteFailed;
    }
}

fn writeFileAtomicC(allocator: std.mem.Allocator, path: []const u8, backup_path: []const u8, data: []const u8) !void {
    if (readFileAllocC(allocator, path)) |prev| {
        defer allocator.free(prev);
        const bak_z = try dupeZ(allocator, backup_path);
        defer allocator.free(bak_z);
        if (fopen(bak_z.ptr, "wb")) |bf| {
            _ = fwrite(prev.ptr, 1, prev.len, bf);
            _ = fclose(bf);
        }
    } else |_| {}

    const tmp_path = try std.fmt.allocPrint(allocator, "{s}.tmp", .{path});
    defer allocator.free(tmp_path);
    const tmp_z = try dupeZ(allocator, tmp_path);
    defer allocator.free(tmp_z);
    const dst_z = try dupeZ(allocator, path);
    defer allocator.free(dst_z);

    const f = fopen(tmp_z.ptr, "wb") orelse return error.WriteFailed;
    if (data.len > 0) {
        const wr = fwrite(data.ptr, 1, data.len, f);
        if (wr != data.len) {
            _ = fclose(f);
            return error.WriteFailed;
        }
    }
    _ = fclose(f);
    if (rename(tmp_z.ptr, dst_z.ptr) != 0) return error.RenameFailed;
}

fn readFullHttpRequest(allocator: std.mem.Allocator, fd: c_int) ![]u8 {
    var buf = std.ArrayList(u8).empty;
    errdefer buf.deinit(allocator);

    var chunk: [8192]u8 = undefined;
    var header_end: ?usize = null;
    var content_length: usize = 0;

    while (true) {
        const n = read(fd, &chunk, chunk.len);
        if (n <= 0) break;
        try buf.appendSlice(allocator, chunk[0..@intCast(n)]);

        if (header_end == null) {
            if (std.mem.indexOf(u8, buf.items, "\r\n\r\n")) |idx| {
                header_end = idx + 4;
                const hdr_slice = buf.items[0..idx];
                var lines = std.mem.splitSequence(u8, hdr_slice, "\r\n");
                while (lines.next()) |line| {
                    if (line.len > 15 and std.ascii.eqlIgnoreCase(line[0..15], "content-length:")) {
                        const val_str = std.mem.trim(u8, line[15..], " \t");
                        content_length = std.fmt.parseInt(usize, val_str, 10) catch 0;
                    }
                }
            }
        }
        if (header_end) |he| {
            if (buf.items.len >= he + content_length) break;
        }
        if (buf.items.len > 32 * 1024 * 1024) return error.PayloadTooLarge;
    }
    return buf.toOwnedSlice(allocator);
}

fn exportToAppleNotes(allocator: std.mem.Allocator, body: []const u8) !void {
    const nl = std.mem.indexOfScalar(u8, body, '\n') orelse body.len;
    const title = std.mem.trim(u8, body[0..nl], "\r ");
    const content = if (nl + 1 < body.len) body[nl + 1 ..] else "";

    try writeTempFile("/tmp/gmix_export_title.txt", title);
    try writeTempFile("/tmp/gmix_export_body.txt", content);

    const cmd =
        "osascript -e 'set noteTitle to (read POSIX file \"/tmp/gmix_export_title.txt\" as «class utf8»)' " ++
        "-e 'set noteBody to (read POSIX file \"/tmp/gmix_export_body.txt\" as «class utf8»)' " ++
        "-e 'tell application \"Notes\"' " ++
        "-e '  if not (exists folder \"GMix Studio Sets\") then make new folder with properties {name:\"GMix Studio Sets\"}' " ++
        "-e '  tell folder \"GMix Studio Sets\" to make new note with properties {name:noteTitle, body:\"<h1>\" & noteTitle & \"</h1><pre style=\\\"font-family:Menlo,monospace;white-space:pre-wrap;\\\">\" & noteBody & \"</pre>\"}' " ++
        "-e '  activate' " ++
        "-e 'end tell'";

    const cmd_z = try dupeZ(allocator, cmd);
    defer allocator.free(cmd_z);
    if (system(cmd_z.ptr) != 0) return error.AppleScriptFailed;
}

fn handleClient(allocator: std.mem.Allocator, fd: c_int, ctx: ServerContext) !void {
    const req = try readFullHttpRequest(allocator, fd);
    defer allocator.free(req);
    if (req.len == 0) return;

    const first_crlf = std.mem.indexOf(u8, req, "\r\n") orelse return;
    const req_line = req[0..first_crlf];
    var toks = std.mem.splitScalar(u8, req_line, ' ');
    const method = toks.next() orelse return;
    const raw_path = toks.next() orelse return;
    const path = if (std.mem.indexOfScalar(u8, raw_path, '?')) |q| raw_path[0..q] else raw_path;

    const body_start = (std.mem.indexOf(u8, req, "\r\n\r\n") orelse req.len) + 4;
    const body = if (body_start <= req.len) req[body_start..] else "";

    if (std.mem.eql(u8, method, "GET") and std.mem.eql(u8, path, "/")) {
        sendResponse(fd, "200 OK", "text/html; charset=utf-8", INDEX_HTML);
        return;
    }

    if (std.mem.eql(u8, method, "GET") and std.mem.eql(u8, path, "/mobile")) {
        sendResponse(fd, "200 OK", "text/html; charset=utf-8", MOBILE_HTML);
        return;
    }

    if (std.mem.eql(u8, method, "GET") and std.mem.eql(u8, path, "/brand/symbol-amber.png")) {
        sendResponse(fd, "200 OK", "image/png", BRAND_SYMBOL_AMBER);
        return;
    }

    if (std.mem.eql(u8, method, "GET") and std.mem.eql(u8, path, "/brand/symbol-black.png")) {
        sendResponse(fd, "200 OK", "image/png", BRAND_SYMBOL_BLACK);
        return;
    }

    if (std.mem.eql(u8, method, "GET") and (std.mem.eql(u8, path, "/brand/icon.png") or std.mem.eql(u8, path, "/favicon.ico"))) {
        sendResponse(fd, "200 OK", "image/png", BRAND_ICON);
        return;
    }

    if (std.mem.eql(u8, method, "GET") and std.mem.eql(u8, path, "/api/vault")) {
        const data = readFileAllocC(allocator, ctx.vault_path) catch {
            sendResponse(fd, "200 OK", "application/json", "{\"sets\":[],\"recipes\":[],\"patches\":[],\"backlog\":[],\"gigs\":[]}");
            return;
        };
        defer allocator.free(data);
        sendResponse(fd, "200 OK", "application/json; charset=utf-8", data);
        return;
    }

    if (std.mem.eql(u8, method, "POST") and std.mem.eql(u8, path, "/api/vault")) {
        writeFileAtomicC(allocator, ctx.vault_path, ctx.backup_path, body) catch {
            sendResponse(fd, "500 Internal Server Error", "application/json", "{\"ok\":false,\"error\":\"save_failed\"}");
            return;
        };
        sendResponse(fd, "200 OK", "application/json", "{\"ok\":true}");
        return;
    }

    if (std.mem.eql(u8, method, "POST") and std.mem.eql(u8, path, "/api/lookup-song")) {
        try writeTempFile("/tmp/gmix_lookup_query.txt", body);
        const cmd = try std.fmt.allocPrint(allocator, "/usr/bin/python3 \"{s}/scripts/lookup_song.py\" < /tmp/gmix_lookup_query.txt", .{ctx.studio_dir});
        defer allocator.free(cmd);
        const out = runCaptureCommand(allocator, cmd) catch {
            sendResponse(fd, "500 Internal Server Error", "application/json", "{\"error\":\"lookup_failed\"}");
            return;
        };
        defer allocator.free(out);
        sendResponse(fd, "200 OK", "application/json; charset=utf-8", out);
        return;
    }

    if (std.mem.eql(u8, method, "POST") and std.mem.eql(u8, path, "/api/export-pdf")) {
        try writeTempFile("/tmp/gmix_pdf_payload.json", body);
        const cmd = try std.fmt.allocPrint(allocator, "/usr/bin/python3 \"{s}/scripts/export_pdf.py\" < /tmp/gmix_pdf_payload.json", .{ctx.studio_dir});
        defer allocator.free(cmd);
        const out = runCaptureCommand(allocator, cmd) catch {
            sendResponse(fd, "500 Internal Server Error", "application/json", "{\"ok\":false,\"error\":\"pdf_failed\"}");
            return;
        };
        defer allocator.free(out);
        sendResponse(fd, "200 OK", "application/json; charset=utf-8", out);
        return;
    }

    if (std.mem.eql(u8, method, "POST") and std.mem.eql(u8, path, "/api/promote")) {
        try writeTempFile("/tmp/gmix_promote_req.json", body);
        const cmd = try std.fmt.allocPrint(allocator, "/usr/bin/python3 \"{s}/scripts/promote_show.py\" < /tmp/gmix_promote_req.json", .{ctx.studio_dir});
        defer allocator.free(cmd);
        const out = runCaptureCommand(allocator, cmd) catch {
            sendResponse(fd, "500 Internal Server Error", "application/json", "{\"ok\":false,\"error\":\"promote_failed\"}");
            return;
        };
        defer allocator.free(out);
        sendResponse(fd, "200 OK", "application/json; charset=utf-8", out);
        return;
    }

    if (std.mem.eql(u8, method, "GET") and std.mem.eql(u8, path, "/api/lan-info")) {
        const ip_raw = runCaptureCommand(allocator, "ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || echo 127.0.0.1") catch try allocator.dupe(u8, "127.0.0.1");
        defer allocator.free(ip_raw);
        const ip = std.mem.trim(u8, ip_raw, " \r\n\t");
        const json_out = try std.fmt.allocPrint(allocator, "{{\"ip\":\"{s}\",\"port\":{d}}}", .{ if (ip.len > 0) ip else "127.0.0.1", ctx.port });
        defer allocator.free(json_out);
        sendResponse(fd, "200 OK", "application/json", json_out);
        return;
    }

    if (std.mem.eql(u8, method, "POST") and std.mem.eql(u8, path, "/api/open-url")) {
        const url = std.mem.trim(u8, body, " \r\n\t");
        if (std.mem.startsWith(u8, url, "https://") or std.mem.startsWith(u8, url, "http://")) {
            // Safe single-quote shell escaping
            try writeTempFile("/tmp/gmix_open_url.txt", url);
            const cmd_z = try dupeZ(allocator, "open \"$(cat /tmp/gmix_open_url.txt)\"");
            defer allocator.free(cmd_z);
            _ = system(cmd_z.ptr);
            sendResponse(fd, "200 OK", "application/json", "{\"ok\":true}");
            return;
        }
        sendResponse(fd, "400 Bad Request", "application/json", "{\"ok\":false}");
        return;
    }

    if (std.mem.eql(u8, method, "POST") and std.mem.eql(u8, path, "/api/reveal-file")) {
        const fpath = std.mem.trim(u8, body, " \r\n\t");
        try writeTempFile("/tmp/gmix_reveal_path.txt", fpath);
        const cmd_z = try dupeZ(allocator, "open -R \"$(cat /tmp/gmix_reveal_path.txt)\"");
        defer allocator.free(cmd_z);
        _ = system(cmd_z.ptr);
        sendResponse(fd, "200 OK", "application/json", "{\"ok\":true}");
        return;
    }

    if (std.mem.eql(u8, method, "POST") and std.mem.eql(u8, path, "/api/export-note")) {
        exportToAppleNotes(allocator, body) catch {
            sendResponse(fd, "500 Internal Server Error", "application/json", "{\"ok\":false,\"error\":\"notes_export_failed\"}");
            return;
        };
        sendResponse(fd, "200 OK", "application/json", "{\"ok\":true}");
        return;
    }

    if (std.mem.eql(u8, method, "POST") and std.mem.eql(u8, path, "/api/open-folder")) {
        const cmd = try std.fmt.allocPrint(allocator, "open \"{s}\"", .{ctx.studio_dir});
        defer allocator.free(cmd);
        const cmd_z = try dupeZ(allocator, cmd);
        defer allocator.free(cmd_z);
        _ = system(cmd_z.ptr);
        sendResponse(fd, "200 OK", "application/json", "{\"ok\":true}");
        return;
    }

    if (std.mem.eql(u8, method, "POST") and std.mem.eql(u8, path, "/api/media/fetch")) {
        try writeTempFile("/tmp/gmix_media_req.json", body);
        const cmd = try std.fmt.allocPrint(allocator, "/usr/bin/python3 \"{s}/scripts/fetch_media.py\" fetch < /tmp/gmix_media_req.json", .{ctx.studio_dir});
        defer allocator.free(cmd);
        const out = runCaptureCommand(allocator, cmd) catch {
            sendResponse(fd, "500 Internal Server Error", "application/json", "{\"ok\":false,\"error\":\"media_fetch_failed\"}");
            return;
        };
        defer allocator.free(out);
        sendResponse(fd, "200 OK", "application/json; charset=utf-8", out);
        return;
    }

    if (std.mem.eql(u8, method, "GET") and std.mem.eql(u8, path, "/api/media/list")) {
        const cmd = try std.fmt.allocPrint(allocator, "/usr/bin/python3 \"{s}/scripts/fetch_media.py\" list", .{ctx.studio_dir});
        defer allocator.free(cmd);
        const out = runCaptureCommand(allocator, cmd) catch {
            sendResponse(fd, "200 OK", "application/json", "{\"items\":[]}");
            return;
        };
        defer allocator.free(out);
        sendResponse(fd, "200 OK", "application/json; charset=utf-8", out);
        return;
    }

    if (std.mem.eql(u8, method, "POST") and std.mem.eql(u8, path, "/api/media/delete")) {
        try writeTempFile("/tmp/gmix_media_del.txt", body);
        const cmd = try std.fmt.allocPrint(allocator, "/usr/bin/python3 \"{s}/scripts/fetch_media.py\" delete < /tmp/gmix_media_del.txt", .{ctx.studio_dir});
        defer allocator.free(cmd);
        const out = runCaptureCommand(allocator, cmd) catch {
            sendResponse(fd, "500 Internal Server Error", "application/json", "{\"ok\":false}");
            return;
        };
        defer allocator.free(out);
        sendResponse(fd, "200 OK", "application/json; charset=utf-8", out);
        return;
    }

    if (std.mem.eql(u8, method, "GET") and std.mem.startsWith(u8, path, "/media/")) {
        const raw_name = path["/media/".len..];
        // Simple safe percent-decode + reject any directory traversal
        var dec = std.ArrayList(u8).empty;
        defer dec.deinit(allocator);
        var i: usize = 0;
        while (i < raw_name.len) : (i += 1) {
            if (raw_name[i] == '%' and i + 2 < raw_name.len) {
                const hv = std.fmt.parseInt(u8, raw_name[i + 1 .. i + 3], 16) catch 0;
                if (hv != 0) {
                    try dec.append(allocator, hv);
                    i += 2;
                    continue;
                }
            }
            try dec.append(allocator, raw_name[i]);
        }
        const fname = dec.items;
        if (fname.len == 0 or std.mem.indexOfScalar(u8, fname, '/') != null or std.mem.indexOf(u8, fname, "..") != null) {
            sendResponse(fd, "400 Bad Request", "text/plain", "invalid_filename");
            return;
        }
        const full_path = try std.fmt.allocPrint(allocator, "{s}/media/{s}", .{ ctx.studio_dir, fname });
        defer allocator.free(full_path);
        const fdata = readFileAllocC(allocator, full_path) catch {
            sendResponse(fd, "404 Not Found", "text/plain", "not_found");
            return;
        };
        defer allocator.free(fdata);
        const mime: []const u8 = if (std.mem.endsWith(u8, fname, ".mp3"))
            "audio/mpeg"
        else if (std.mem.endsWith(u8, fname, ".wav"))
            "audio/wav"
        else if (std.mem.endsWith(u8, fname, ".mp4"))
            "video/mp4"
        else
            "application/octet-stream";
        sendResponse(fd, "200 OK", mime, fdata);
        return;
    }

    sendResponse(fd, "404 Not Found", "application/json", "{\"error\":\"not_found\"}");
}
