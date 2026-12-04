/* 宝石切磨鉴证台 · mounts（出证席：齐套闸 + 行内立证 + 夹层册） */
(function () {
  GF.bindPage({
    active: 'mounts',
    apiBase: '/api/mounts',
    preferredKeys: ['id', 'mount_no', 'stone_no', 'mount_style', 'status', 'gate_state', 'note'],
    issueColumn: true,
    formMap: {

    },
    onRefresh: function () {
      // 每次列表刷新后同步夹层册影子与账实对账（拒证同事务双写后即时可见）
      return GF.loadShadowBoard();
    },
  });
})();
