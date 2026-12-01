/* SPDX-License-Identifier: GPL-2.0 */
/* KSU4K: 5.x 的 objsec.h 提供 selinux_inode()/selinux_cred()/selinux_superblock() 访问器，
 * 4.x 只有裸字段。这里补齐同名内联函数，体积和语义完全等价。 */
#ifndef __KSU4K_SELINUX_COMPAT4X_H
#define __KSU4K_SELINUX_COMPAT4X_H

#include <linux/version.h>

#if LINUX_VERSION_CODE < KERNEL_VERSION(5, 0, 0)
#include "objsec.h"

#ifndef selinux_inode
static inline struct inode_security_struct *selinux_inode(const struct inode *inode)
{
	return (struct inode_security_struct *)inode->i_security;
}
#endif

#ifndef selinux_cred
static inline struct task_security_struct *selinux_cred(const struct cred *cred)
{
	return (struct task_security_struct *)cred->security;
}
#endif

#ifndef selinux_superblock
static inline struct superblock_security_struct *selinux_superblock(const struct super_block *sb)
{
	return (struct superblock_security_struct *)sb->s_security;
}
#endif
#endif /* < 5.0 */

#endif
