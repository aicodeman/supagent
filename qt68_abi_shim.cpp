// Qt 6.8.3 插件 -> Qt 6.8.0 运行时 ABI 垫片
// 插件(plucky 构建)引用模板版 QWindowSystemInterface::handleContextMenuEvent<DefaultDelivery>，
// 而 6.8.0 导出的是非模板同名函数。此垫片把模板版转发到 6.8.0 版（语义等价：DefaultDelivery=立即投递）。
namespace Qt { enum KeyboardModifier : int; }
template <typename T> class QFlags { int bits; };  // 仅需完整类型以便按值转发
class QWindow;
class QPoint;

namespace QWindowSystemInterface {
struct DefaultDelivery {};
// Qt 6.8.0 libQt6Gui 导出（非模板）
bool handleContextMenuEvent(QWindow *w, bool b, const QPoint &g, const QPoint &l,
                            QFlags<Qt::KeyboardModifier> m);
// Qt 6.8.3 插件引用（模板）
template <typename Delivery>
bool handleContextMenuEvent(QWindow *w, bool b, const QPoint &g, const QPoint &l,
                            QFlags<Qt::KeyboardModifier> m) {
    return handleContextMenuEvent(w, b, g, l, m);
}
template bool handleContextMenuEvent<DefaultDelivery>(QWindow *, bool, const QPoint &,
                                                      const QPoint &, QFlags<Qt::KeyboardModifier>);
}  // namespace QWindowSystemInterface
