const std = @import("std");
const server = @import("server.zig");

extern "c" fn getenv(name: [*:0]const u8) ?[*:0]const u8;
extern fn gmix_launch_mac_window(url_cstr: [*:0]const u8) void;

pub fn main() !void {
    const allocator = std.heap.c_allocator;

    const home = if (getenv("HOME")) |p| std.mem.span(p) else "/Users/genielove";

    const studio_dir = try std.fmt.allocPrint(allocator, "{s}/GMixStudio", .{home});
    const vault_path = try std.fmt.allocPrint(allocator, "{s}/GMixStudio/data/vault.json", .{home});
    const backup_path = try std.fmt.allocPrint(allocator, "{s}/GMixStudio/data/vault.backup.json", .{home});

    const ctx = try server.initServer(vault_path, backup_path, studio_dir);

    const thread = try std.Thread.spawn(.{}, server.serveForever, .{ctx});
    thread.detach();

    const url_z = try std.fmt.allocPrintSentinel(allocator, "http://127.0.0.1:{d}/", .{ctx.port}, 0);
    defer allocator.free(url_z);

    // Blocks on macOS Cocoa NSApplication run loop until user quits (Cmd+Q)
    gmix_launch_mac_window(url_z.ptr);
}
